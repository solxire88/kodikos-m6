"""Observations rebuilt from `track_obs` rows (needs TEST_DATABASE_URL for the database part)."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from barn_contracts import errors
from barn_orchestrator.demo import build
from barn_orchestrator.feed import TrackObsFeed, feed_observations, observations_from_rows
from barn_testkit.db import migrated_database, require_test_db

SITE = "site-feed"
T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def row(frame: int, track: int, *, model=("cow-behaviour", "1.0.0"), cow=None, **kw):
    base = {
        "ts": T0 + timedelta(seconds=frame),
        "ingest_ts": T0 + timedelta(seconds=frame + 1),
        "source": "sim", "cam_id": "cam1", "frame_seq": frame, "track_id": track,
        "model_name": model[0], "model_version": model[1], "shadow": False,
        "bbox": [0.1, 0.1, 0.4, 0.5], "det_p": 0.9, "zone": "feed_alley",
        "posture": "standing", "posture_p": 0.8, "behaviour": "eating", "behaviour_p": 0.7,
        "cow_id": cow, "id_method": "rfid_bound" if cow else "unresolved",
        "id_confidence": 0.9 if cow else 0.0,
    }  # fmt: skip
    return {**base, **kw}


def test_rows_of_one_frame_become_one_valid_observation():
    rows = [row(1, 1, cow="4100"), row(1, 2), row(2, 1, cow="4100")]
    frames = observations_from_rows(SITE, rows)
    assert [(f["frame_seq"], len(f["tracks"])) for f in frames] == [(1, 2), (2, 1)]
    for f in frames:
        assert errors("cow.observation.v1", f) == []
    first = frames[0]["tracks"]
    assert first[0]["cow_id"] == "4100" and "cow_id" not in first[1]
    assert frames[0]["ts"].endswith("Z") and frames[0]["model"] == {
        "name": "cow-behaviour",
        "version": "1.0.0",
    }


def test_shadow_and_other_models_are_separate_frames():
    rows = [row(1, 1), row(1, 1, shadow=True), row(1, 1, model=("other", "2"))]
    assert len(observations_from_rows(SITE, rows)) == 3


@pytest.fixture
def db():
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Sim barn')", (SITE,))
            conn.execute(
                "INSERT INTO camera (site_id, cam_id, name) VALUES (%s, 'cam1', 'Feed')", (SITE,)
            )
        yield url


def insert(url: str, rows: list[dict]) -> None:
    cols = list(rows[0])
    marks = ", ".join(["%s"] * len(cols))
    sql = f"INSERT INTO track_obs (site_id, {', '.join(cols)}) VALUES (%s, {marks})"
    with psycopg.connect(url, autocommit=True) as conn:
        for r in rows:
            conn.execute(sql, (SITE, *[r[c] for c in cols]))


def test_poll_records_new_frames_once_and_keeps_only_the_newest(db):
    orch = build(frames=0)
    orch.observations.clear()
    feed = TrackObsFeed(db, SITE, orch, lookback=timedelta(days=3650), keep=3)
    now = datetime.now(UTC)
    rows = [
        row(f, t, ts=now - timedelta(seconds=30 - f), ingest_ts=now - timedelta(seconds=30 - f))
        for f in range(1, 6)
        for t in (1, 2)
    ]
    insert(db, rows)
    with psycopg.connect(db, autocommit=True, row_factory=dict_row) as conn:
        assert feed.poll(conn) == 5
        assert feed.poll(conn) == 0  # nothing new: the same rows are not taken twice
        key = ("cow-behaviour", "1.0.0")
        assert [o["frame_seq"] for o in orch.observations[key]] == [3, 4, 5]  # keep=3
        insert(db, [row(9, 1, ts=now, ingest_ts=now)])
        assert feed.poll(conn) == 1


def test_an_unregistered_model_is_counted_not_stored(db):
    orch = build(frames=0)
    orch.observations.clear()
    feed = TrackObsFeed(db, SITE, orch, lookback=timedelta(days=3650))
    now = datetime.now(UTC)
    insert(db, [row(1, 1, model=("ghost", "1.0.0"), ts=now, ingest_ts=now)])
    with psycopg.connect(db, autocommit=True, row_factory=dict_row) as conn:
        assert feed.poll(conn) == 0
    assert feed.refused == 1 and ("ghost", "1.0.0") not in orch.observations


def test_the_thread_loop_stops_when_asked(db):
    orch = build(frames=0)
    stop = threading.Event()
    t = threading.Thread(target=feed_observations, args=(db, SITE, orch, stop, 0.05), daemon=True)
    t.start()
    stop.set()
    t.join(5)
    assert not t.is_alive()
