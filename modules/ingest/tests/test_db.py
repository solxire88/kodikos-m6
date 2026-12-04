"""Against a real migrated database (TEST_DATABASE_URL), writing as the barn_ingest role."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from barn_ingest.config import Settings
from barn_ingest.main import replay
from barn_ingest.pipeline import Ingestor
from barn_ingest.repository import PgRepository
from barn_testkit.db import migrated_database, require_test_db
from tests.helpers import HERD, IN_GATE, at, frames, read, reading, send, status

FIXTURE = Path(__file__).parents[1] / "fixtures" / "sim-demo-milking-6min.jsonl.gz"
TABLES = ("reader_event", "track_obs", "sensor_reading", "device_status", "system_health",
          "sim_truth", "data_gap")  # fmt: skip


@pytest.fixture
def db() -> Iterator[str]:
    import psycopg

    with migrated_database(require_test_db()) as url, psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO site (site_id, name) VALUES ('site-dev', 'Dev');"
            "INSERT INTO camera (site_id, cam_id, name) VALUES ('site-dev', 'cam1', 'Cam 1');"
            "INSERT INTO reader (site_id, reader_id, kind, tag_type) VALUES"
            " ('site-dev', 'reader-feed-1', 'feed_fence', 'uhf_epc'),"
            " ('site-dev', 'reader-gate-1', 'gate', 'uhf_epc');"
            "INSERT INTO zone (site_id, name, cam_id, roi, reader_id) VALUES"
            " ('site-dev', 'feed_alley', 'cam1', '[[0,0],[1,0],[1,0.45],[0,0.45]]',"
            "  'reader-feed-1'),"
            " ('site-dev', 'gate', 'cam1', '[[0.7,0.5],[1,0.5],[1,1],[0.7,1]]', 'reader-gate-1')"
        )
        for cow in HERD:
            conn.execute(
                "INSERT INTO cow (site_id, cow_id, farm_number, status)"
                " VALUES ('site-dev', %s, %s, 'lactating')",
                (cow.cow_id, cow.cow_id),
            )
            conn.execute(
                "INSERT INTO cow_tag (site_id, cow_id, tag_id, tag_type, valid_from)"
                " VALUES ('site-dev', %s, %s, 'uhf_epc', '2026-01-01Z')",
                (cow.cow_id, cow.uhf_tag),
            )
            conn.execute(
                "INSERT INTO device (site_id, device_id, kind) VALUES ('site-dev', %s, 'wearable')",
                (f"wear-{cow.cow_id}",),
            )
            conn.execute(
                "INSERT INTO device_assignment (site_id, device_id, cow_id, valid_from)"
                " VALUES ('site-dev', %s, %s, '2026-01-01Z')",
                (f"wear-{cow.cow_id}", cow.cow_id),
            )
        conn.commit()
        yield url


def counts(url: str) -> dict[str, int]:
    import psycopg

    with psycopg.connect(url) as conn:
        return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}


def test_ingest_role_can_do_everything_it_needs(db):
    repo = PgRepository(db, role="barn_ingest")
    ing = Ingestor(Settings(), repo)
    assert len(ing.identity.reader_zones) == 2 and ing.identity.tag_cow(HERD[0].uhf_tag, at(0))
    for msg in [*frames(0, 6, [(7, IN_GATE)]), read(3, cow_index=3), status(0)]:
        send(ing, *msg)
    send(ing, *reading(0, "wear-4100", [("body_temp_c", 43.0, "degC")]))
    send(ing, *reading(60, "wear-4100", [("body_temp_c", 38, "degC"), ("steps", 120.5, "count")]))
    ing.tick(at(500))  # opens a gap
    send(ing, *status(600))  # closes it
    assert ing.finish()
    repo.close()

    import psycopg

    with psycopg.connect(db) as conn:
        bound = conn.execute(
            "SELECT DISTINCT cow_id, id_method FROM track_obs WHERE track_id = 7"
        ).fetchall()
        temp = conn.execute(
            "SELECT cow_id, plausible FROM sensor_reading ORDER BY ts LIMIT 1"
        ).fetchone()
        n_readings = conn.execute("SELECT count(*) FROM sensor_reading").fetchone()[0]
        gap = conn.execute("SELECT scope, from_ts, to_ts, reason_key FROM data_gap").fetchone()
    assert bound == [(HERD[3].cow_id, "rfid_bound")]
    assert temp == ("4100", False)
    assert n_readings == 3  # int and float values in one batch
    assert gap == ("reader-gate-1", at(0), at(600), "gap.reason.device_silent")


def test_replaying_the_fixture_twice_adds_nothing(db):
    first = replay(FIXTURE, Ingestor(Settings(), PgRepository(db, role="barn_ingest")))
    assert first["rejected"] == {}
    after_one = counts(db)
    assert after_one["reader_event"] == 70 and after_one["track_obs"] > 1000
    second = replay(FIXTURE, Ingestor(Settings(), PgRepository(db, role="barn_ingest")))
    after_two = counts(db)
    # sim_truth has no unique key in the DB contract; a fresh process cannot filter repeats
    assert {k: v for k, v in after_two.items() if k != "sim_truth"} == {
        k: v for k, v in after_one.items() if k != "sim_truth"
    }
    assert sum(second["written"].get(t, 0) for t in TABLES if t != "sim_truth") == 0
