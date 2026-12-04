"""Against a real migrated database (TEST_DATABASE_URL), working as the barn_detection role."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from barn_detection.config import MODULE_ROOT, Settings, load_rules
from barn_detection.engine import Engine
from barn_detection.repository import PgRepository
from barn_testkit.db import migrated_database, require_test_db

RULES = load_rules(MODULE_ROOT / "rules" / "rules.v0.yaml")
T0 = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)  # 07:00 site time


@pytest.fixture
def db() -> Iterator[str]:
    with migrated_database(require_test_db()) as url, psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO site (site_id, name) VALUES ('site-dev', 'Dev');"
            "INSERT INTO camera (site_id, cam_id, name) VALUES ('site-dev', 'cam1', 'Cam 1');"
            "INSERT INTO reader (site_id, reader_id, kind, tag_type) VALUES"
            " ('site-dev', 'reader-feed-1', 'feed_fence', 'uhf_epc');"
            "INSERT INTO zone (site_id, name, cam_id, roi, reader_id) VALUES"
            " ('site-dev', 'feed_alley', 'cam1', '[[0,0],[1,0],[1,0.45],[0,0.45]]',"
            "  'reader-feed-1')"
        )
        for cow in ("4100", "4101"):
            conn.execute(
                "INSERT INTO cow (site_id, cow_id, farm_number, status)"
                " VALUES ('site-dev', %s, %s, 'lactating')",
                (cow, cow),
            )
            conn.execute(
                "INSERT INTO cow_tag (site_id, cow_id, tag_id, tag_type, valid_from)"
                " VALUES ('site-dev', %s, %s, 'uhf_epc', '2026-01-01Z')",
                (cow, f"E200{cow}"),
            )
            conn.execute(
                "INSERT INTO device (site_id, device_id, kind) VALUES ('site-dev', %s, 'wearable')",
                (f"wear-{cow}",),
            )
            conn.execute(
                "INSERT INTO device_assignment (site_id, device_id, cow_id, valid_from)"
                " VALUES ('site-dev', %s, %s, '2026-01-01Z')",
                (f"wear-{cow}", cow),
            )
        conn.commit()
        yield url


def repo(url: str) -> PgRepository:
    return PgRepository(url, "site-dev", RULES, role="barn_detection")


def reads(conn, cow: str, start: datetime, minutes: int) -> None:
    """Feed-fence reads every 30 s for `minutes` minutes."""
    for k in range(minutes * 2):
        conn.execute(
            "INSERT INTO reader_event (site_id, ts, source, reader_id, antenna, tag_id, tag_type,"
            " rssi, cow_id) VALUES ('site-dev', %s, 'sim', 'reader-feed-1', 1, %s, 'uhf_epc', -55,"
            " %s)",
            (start + timedelta(seconds=30 * k), f"E200{cow}", cow),
        )


def feature(conn, cow: str, metric: str) -> list[tuple]:
    return conn.execute(
        "SELECT ts, value, coverage FROM cow_feature_1min WHERE cow_id = %s AND metric = %s"
        " ORDER BY ts",
        (cow, metric),
    ).fetchall()


def test_feeding_minutes_visits_and_untagged_minutes(db):
    with psycopg.connect(db) as conn:
        reads(conn, "4100", T0 + timedelta(minutes=10), 10)  # one meal: 10 minutes
        reads(conn, "4100", T0 + timedelta(minutes=40), 5)  # a second visit after a long pause
        conn.commit()
    r = repo(db)
    assert r.build_features(T0, T0 + timedelta(hours=1), "sim") > 0
    r.commit()
    with psycopg.connect(db) as conn:
        feeding = feature(conn, "4100", "feeding_min")
        assert len(feeding) == 60 and sum(v for _, v, _ in feeding) == 15
        assert all(c == 1.0 for _, _, c in feeding)
        assert sum(v for _, v, _ in feature(conn, "4100", "feed_visits")) == 2
        assert sum(v for _, v, _ in feature(conn, "4101", "feeding_min")) == 0  # eats nothing


def test_reader_outage_leaves_holes_not_zeros(db):
    with psycopg.connect(db) as conn:
        conn.execute(
            "INSERT INTO data_gap (site_id, scope, from_ts, to_ts, reason_key) VALUES"
            " ('site-dev', 'reader-feed-1', %s, %s, 'gap.reason.last_will')",
            (T0 + timedelta(minutes=20), T0 + timedelta(minutes=30)),
        )
        conn.commit()
    r = repo(db)
    r.build_features(T0, T0 + timedelta(hours=1), "sim")
    r.commit()
    with psycopg.connect(db) as conn:
        assert len(feature(conn, "4100", "feeding_min")) == 50, "10 outage minutes have no rows"


def test_wearable_windows_become_rates_and_ignore_bad_readings(db):
    ts = T0 + timedelta(minutes=15)  # a 15 min window ends at ts
    with psycopg.connect(db) as conn:
        for cow, quality, plausible in (("4100", "ok", True), ("4101", "ok", False)):
            conn.execute(
                "INSERT INTO sensor_reading (site_id, ts, source, device_id, cow_id, metric, value,"
                " unit, window_s, quality, plausible) VALUES ('site-dev', %s, 'sim', %s, %s,"
                " 'lying_min', 12, 'min', 900, %s, %s)",
                (ts, f"wear-{cow}", cow, quality, plausible),
            )
        conn.commit()
    r = repo(db)
    r.build_features(T0, T0 + timedelta(hours=1), "sim")
    r.commit()
    with psycopg.connect(db) as conn:
        rows = feature(conn, "4100", "lying_min")
        assert len(rows) == 15 and rows[0][0] == T0
        assert sum(v for _, v, _ in rows) == pytest.approx(12.0)
        assert feature(conn, "4101", "lying_min") == []


def test_rebuilding_is_idempotent(db):
    with psycopg.connect(db) as conn:
        reads(conn, "4100", T0, 5)
        conn.commit()
    r = repo(db)
    for _ in range(2):
        r.build_features(T0, T0 + timedelta(hours=1), "sim")
        r.commit()
    with psycopg.connect(db) as conn:
        assert len(feature(conn, "4100", "feeding_min")) == 60


def test_role_can_write_alerts_but_never_read_truth_or_notes(db):
    r = repo(db)
    alert_id = r.insert_alert({
        "cow_id": "4100", "type": "possible_heat", "severity": "watch", "score": 3.0,
        "title_key": "alert.heat.title", "title_params": {"cow_id": "4100"},
        "evidence": {"items": [], "reasons": [], "record_context": []},
        "rule_version": "v0.1", "dedup_key": "possible_heat:4100", "source": "sim",
        "opened_at": T0,
    })  # fmt: skip
    r.update_alert(alert_id, {"severity": "warn", "updated_at": T0 + timedelta(hours=1)})
    r.commit()
    assert [(a.id, a.severity) for a in r.alerts_active()] == [(alert_id, "warn")]
    for table in ("sim_truth", "cow_note", "cow_document"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            r._conn.execute(f"SELECT 1 FROM {table} LIMIT 1")
        r.rollback()


def test_open_alert_dedup_is_enforced_by_the_database(db):
    r = repo(db)
    row = {
        "cow_id": "4100", "type": "possible_heat", "severity": "watch", "score": 3.0,
        "title_key": "alert.heat.title", "title_params": {}, "evidence": {},
        "rule_version": "v0.1", "dedup_key": "possible_heat:4100", "source": "sim",
        "opened_at": T0,
    }  # fmt: skip
    r.insert_alert(row)
    r.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        r.insert_alert(row)
    r.rollback()


def test_engine_runs_on_an_empty_herd_without_alerts_or_errors(db):
    eng = Engine(Settings(site_id="site-dev", coverage_min=0.6), RULES, repo(db))
    rep = eng.run(T0 + timedelta(days=1))
    assert (rep.opened, rep.cows) == (0, 2) and eng.health()["status"] == "ok"
