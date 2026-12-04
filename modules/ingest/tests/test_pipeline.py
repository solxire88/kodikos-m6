"""Routing, idempotency, rejection, identity lookups, plausibility and failure handling."""

import json
from datetime import timedelta

import pytest

from barn_contracts import errors
from barn_ingest.config import Settings
from barn_ingest.mqtt_runner import SUBSCRIPTIONS
from barn_ingest.pipeline import Ingestor
from barn_ingest.plausibility import plausible
from barn_ingest.repository import MemoryRepository, Validity
from barn_testkit.mqtt import FakeBroker
from barn_testkit.streams import observation_stream, reader_stream
from tests.helpers import (
    HERD,
    LONG_AGO,
    at,
    directory,
    frame,
    health,
    pipeline,
    read,
    reading,
    send,
    status,
)


def wire(broker: FakeBroker, ing: Ingestor) -> None:
    for pattern in SUBSCRIPTIONS:
        broker.subscribe(pattern, lambda t, p: ing.handle(t, json.dumps(p).encode()))


def publish_streams(broker: FakeBroker) -> None:
    tags = [c.uhf_tag for c in HERD[:10]]
    for msg in observation_stream(30):
        broker.publish("barn/site-dev/cam/cam1/obs/v1", msg)
    for msg in reader_stream(tags):
        broker.publish("barn/site-dev/reader/reader-feed-1/read/v1", msg)
    for args in (status(0), status(30), reading(0, "wear-4100", [("body_temp_c", 38.6, "degC")]),
                 health(0, "vision-cam1")):  # fmt: skip
        broker.publish(*args)


def test_replaying_the_same_messages_twice_writes_no_duplicates():
    ing, repo = pipeline()
    broker = FakeBroker()
    wire(broker, ing)
    publish_streams(broker)
    assert ing.finish()
    first = {t: len(rows) for t, rows in repo.rows.items()}
    assert first["reader_event"] == 10 and first["track_obs"] == 30
    publish_streams(broker)  # QoS 1 redelivery
    assert ing.finish()
    assert {t: len(rows) for t, rows in repo.rows.items()} == first
    assert ing.duplicates["reader_event"] == 10


def test_invalid_messages_are_counted_and_never_written():
    ing, repo = pipeline()
    t_read, p_read = read(0)
    cases = {
        "bad_json": (t_read, b"{not json"),
        "unknown_topic": ("barn/site-dev/reader/reader-gate-1/v1", json.dumps(p_read).encode()),
        "schema_mismatch": ("barn/site-dev/cam/cam1/obs/v1", json.dumps(p_read).encode()),
        "unknown_site": (t_read.replace("site-dev", "site-x"), json.dumps(p_read).encode()),
        "id_mismatch": (t_read.replace("gate", "feed"), json.dumps(p_read).encode()),
        "invalid": (t_read, json.dumps({**p_read, "rssi": 99}).encode()),
    }
    for reason, (topic, raw) in cases.items():
        assert not ing.handle(topic, raw), reason
    assert ing.finish()
    assert dict(ing.rejected) == dict.fromkeys(cases, 1)
    assert all(not rows for rows in repo.rows.values())


@pytest.mark.parametrize("ts", ["2026-12-04T10:00:00+00:00", "2026-12-04T11:00:00+01:00",
                                "2026-12-04T10:00Z", "2026-12-04 10:00:00Z"])  # fmt: skip
def test_non_utc_timestamps_are_rejected(ts):
    ing, _ = pipeline()
    topic, payload = read(0)
    assert not send(ing, topic, {**payload, "ts": ts})


def test_unknown_fields_are_ignored():
    ing, _repo = pipeline()
    topic, payload = read(0)
    assert send(ing, topic, {**payload, "future_field": 1})


def test_tag_resolution_honours_validity_dates():
    cow_a, cow_b = HERD[0].cow_id, HERD[1].cow_id
    tag = HERD[0].uhf_tag
    d = directory(
        tags=[Validity(tag, cow_a, LONG_AGO, at(100)), Validity(tag, cow_b, at(100), None)]
    )
    repo = MemoryRepository(d)
    ing = Ingestor(Settings(), repo)
    send(ing, *read(50))
    send(ing, *read(150))
    ing.finish()
    assert [r["cow_id"] for r in repo.rows["reader_event"]] == [cow_a, cow_b]


def test_unknown_tag_is_stored_with_null_cow():
    ing, repo = pipeline()
    topic, payload = read(0)
    send(ing, topic, {**payload, "tag_id": "E2801160600000000000FFFF"})
    ing.finish()
    assert repo.rows["reader_event"][0]["cow_id"] is None
    assert ing.unknown_tags["E2801160600000000000FFFF"] == 1


def test_wearable_reading_maps_to_cow_and_flags_implausible_temperature():
    ing, repo = pipeline()
    metrics = [("body_temp_c", 34.9, "degC"), ("body_temp_c", 38.5, "degC")]
    send(ing, *reading(0, "wear-4100", metrics[:1]))
    send(ing, *reading(60, "wear-4100", metrics[1:]))
    send(ing, *reading(0, "env-barn-1", [("thi", 70, "index")], device_kind="env_sensor"))
    ing.finish()
    rows = repo.rows["sensor_reading"]
    assert [(r["cow_id"], r["value"], r["plausible"]) for r in rows] == [
        ("4100", 34.9, False),
        ("4100", 38.5, True),
        (None, 70, True),
    ]


@pytest.mark.parametrize(
    ("metric", "value", "window", "ok"),
    [("body_temp_c", 35.0, None, True), ("body_temp_c", 42.0, None, True),
     ("body_temp_c", 42.1, None, False), ("body_temp_c", 34.99, None, False),
     ("rumination_min", 15, 900, True), ("rumination_min", 16, 900, False),
     ("battery_pct", 101, None, False), ("activity_index", -1, None, False),
     ("some_new_metric", -5, None, True), ("body_temp_c", float("nan"), None, False)],
)  # fmt: skip
def test_plausibility(metric, value, window, ok):
    assert plausible(metric, value, window) is ok


def test_shadow_observations_are_stored_as_shadow():
    ing, repo = pipeline()
    send(ing, *frame(0, [(1, [0.1, 0.1, 0.2, 0.2])], shadow=True))
    ing.finish()
    assert repo.rows["track_obs"][0]["shadow"] is True


def test_sim_truth_redelivery_is_filtered():
    ing, repo = pipeline()
    payload = {"schema": "sim.truth.v1", "ts": "2026-12-04T10:00:00.000Z", "site_id": "site-dev",
               "source": "sim", "scenario_id": "demo", "kind": "state_change", "cow_id": "4100",
               "state": "in_heat"}  # fmt: skip
    for _ in range(3):
        send(ing, "barn/site-dev/sim/truth/v1", payload)
    ing.finish()
    assert len(repo.rows["sim_truth"]) == 1
    assert repo.rows["sim_truth"][0]["payload"] == payload


class FlakyRepository(MemoryRepository):
    def __init__(self, *a, fail: int = 1, **kw):
        super().__init__(*a, **kw)
        self.fail = fail
        self.rollbacks = 0

    def insert(self, table, rows):
        if rows and self.fail:
            self.fail -= 1
            raise ConnectionError("db down")
        return super().insert(table, rows)

    def rollback(self):
        self.rollbacks += 1


def test_database_failure_keeps_the_batch_for_retry():
    repo = FlakyRepository(directory(), fail=1)
    ing = Ingestor(Settings(), repo)
    send(ing, *read(0))
    assert ing.flush() is False
    assert ing.db_ok is False and repo.rollbacks == 1
    assert ing.health()["status"] == "down"
    assert ing.flush() is True
    assert len(repo.rows["reader_event"]) == 1 and ing.db_ok


def test_own_health_message_follows_the_contract():
    ing, _repo = pipeline()
    send(ing, *read(0), received=at(1))
    ing.handle("barn/site-dev/x/v1", b"{}")
    ing.mqtt_ok = True
    msg = ing.health(at(2))
    assert errors("system.health.v1", msg) == []
    assert msg["component"] == "ingest" and msg["status"] == "ok"
    lag = next(c for c in msg["checks"] if c["name"] == "lag")
    assert lag["value"] == 1.0


def test_health_is_published_on_its_interval():
    published = []
    repo = MemoryRepository(directory())
    ing = Ingestor(Settings(health_interval_s=30), repo, publish=lambda t, p: published.append(t))
    ing.tick(at(0))
    ing.tick(at(10))
    ing.tick(at(31))
    assert published == ["barn/site-dev/health/ingest/v1"] * 2


def test_directory_refresh_picks_up_new_tags():
    repo = MemoryRepository(directory(tags=[]))
    ing = Ingestor(Settings(directory_refresh_s=60), repo)
    send(ing, *read(0))
    repo.directory = directory()
    ing.tick(at(0))
    ing.tick(at(0) + timedelta(seconds=61))
    send(ing, *read(70))
    ing.finish()
    assert [r["cow_id"] for r in repo.rows["reader_event"]] == [None, HERD[0].cow_id]


class PoisonRepository(MemoryRepository):
    """Rejects body temperatures of exactly 99 like a CHECK constraint would."""

    def insert(self, table, rows):
        if any(r.get("value") == 99 for r in rows):
            raise ValueError("check constraint")
        return super().insert(table, rows)


def test_a_bad_row_is_dead_lettered_and_the_rest_written():
    repo = PoisonRepository(directory())
    ing = Ingestor(Settings(), repo)
    send(ing, *reading(0, "wear-4100", [("body_temp_c", 38.5, "degC")]))
    send(ing, *reading(60, "wear-4100", [("body_temp_c", 99, "degC")]))
    send(ing, *read(0))
    assert ing.flush() is True
    assert [r["value"] for r in repo.rows["sensor_reading"]] == [38.5]
    assert len(repo.rows["reader_event"]) == 1
    assert ing.rejected["db_rejected"] == 1
    assert ing.written["sensor_reading"] == 1 and ing.pending() == 0


def test_rolled_back_last_will_gap_is_opened_again():
    repo = FlakyRepository(directory(), fail=1)
    ing = Ingestor(Settings(), repo)
    send(ing, *read(0))
    send(ing, *status(0))
    send(ing, *status(10, state="offline", last_will=True))
    repo.gaps.clear()  # what a rollback does to the gap row
    assert ing.flush() is False  # db down: rollback, then reload
    [gap] = repo.gaps.values()
    assert gap["reason_key"] == "gap.reason.last_will" and gap["to_ts"] is None
    assert ing.flush() is True
