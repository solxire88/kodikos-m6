"""Engine behaviour: determinism, honesty rules, faults, identity sources and signals."""

from __future__ import annotations

import itertools
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from barn_testkit.herd import sample_herd
from barnsim.engine import Simulator
from tests.conftest import ANCHOR, demo_scenario, run_sim


def _schema(msg) -> str:
    return msg.payload["schema"]


def test_same_seed_same_stream():
    sc = demo_scenario(backfill_days=0.25)
    a = [(m.topic, m.payload) for m in Simulator(sc, ANCHOR).messages(ANCHOR)]
    b = [(m.topic, m.payload) for m in Simulator(sc, ANCHOR).messages(ANCHOR)]
    assert a == b and len(a) > 1000


def test_other_seed_other_stream():
    a = [m.payload for m in Simulator(demo_scenario(backfill_days=0.25), ANCHOR).messages(ANCHOR)]
    b = [
        m.payload
        for m in Simulator(demo_scenario(backfill_days=0.25, seed=43), ANCHOR).messages(ANCHOR)
    ]
    assert a != b


def test_messages_are_in_time_order(demo):
    _, msgs = demo
    assert all(x.at <= y.at for x, y in itertools.pairwise(msgs))


def test_every_message_is_simulated(demo):
    _, msgs = demo
    assert {m.payload["source"] for m in msgs} == {"sim"}
    assert {m.payload["site_id"] for m in msgs} == {"site-dev"}


def test_latent_state_only_in_truth(demo):
    _, msgs = demo
    for m in msgs:
        if _schema(m) != "sim.truth.v1":
            assert "state" not in m.payload and "/sim/" not in m.topic


def test_topic_ids_match_payload(demo):
    _, msgs = demo
    for m in msgs:
        p, parts = m.payload, m.topic.split("/")
        assert parts[0] == "barn" and parts[1] == p["site_id"] and parts[-1] == "v1"
        if _schema(m) == "reader.event.v1":
            assert parts[2:4] == ["reader", p["reader_id"]]
        elif _schema(m) in ("sensor.reading.v1", "device.status.v1"):
            assert parts[3] == p["device_id"]
        elif _schema(m) == "cow.observation.v1":
            assert parts[2:4] == ["cam", p["cam_id"]]


def test_tags_are_the_seeded_herd(demo):
    _, msgs = demo
    seeded = {c.uhf_tag for c in sample_herd(40, seed=42)}  # same call as modules/db seed
    read = {m.payload["tag_id"] for m in msgs if _schema(m) == "reader.event.v1"}
    assert read and read <= seeded
    assert len(read) == 40


def test_backfill_has_no_camera_or_heartbeats_live_has_both(demo):
    sim, msgs = demo
    before = Counter(_schema(m) for m in msgs if m.at < sim.anchor)
    after = Counter(_schema(m) for m in msgs if m.at >= sim.anchor)
    assert before["cow.observation.v1"] == 0
    assert after["cow.observation.v1"] > 0
    heartbeats_before = [
        m
        for m in msgs
        if m.at < sim.anchor
        and _schema(m) == "device.status.v1"
        and m.payload["status"] == "online"
        and m.at > sim.start
    ]
    online_after_faults = {m.payload["device_id"] for m in heartbeats_before}
    fault_targets = {f.target for f in sim.faults}
    assert online_after_faults <= fault_targets, "backfill sends status changes only"
    assert after["device.status.v1"] > 40


def test_gate_reads_once_per_lactating_cow_per_milking(demo):
    sim, msgs = demo
    gate = [
        m
        for m in msgs
        if _schema(m) == "reader.event.v1" and m.payload["reader_id"] == sim.sc.gate_reader
    ]
    per_day = Counter((m.at.date(), m.payload["tag_id"]) for m in gate)
    lactating = sum(c.lactating for c in sim.herd)
    full_day = sim.start.date() + timedelta(days=1)
    tags_that_day = [n for (day, _), n in per_day.items() if day == full_day]
    assert len(tags_that_day) == lactating
    assert set(tags_that_day) == {2}, "two milkings a day, one gate read each"


def test_gate_read_has_exactly_one_gate_track_within_two_seconds():
    """Brief 3.3 binding rule needs a single candidate track in the gate ROI."""
    milking = datetime(2026, 12, 4, 4, 0, tzinfo=UTC)  # 05:00 Africa/Algiers
    sim = Simulator(demo_scenario(backfill_days=0, events=()), milking, start=milking)
    msgs = list(sim.messages(milking + timedelta(minutes=40)))
    frames = [m for m in msgs if _schema(m) == "cow.observation.v1"]
    gate_reads = [
        m
        for m in msgs
        if _schema(m) == "reader.event.v1" and m.payload["reader_id"] == sim.sc.gate_reader
    ]
    assert len(gate_reads) == sum(c.lactating for c in sim.herd)
    for read in gate_reads:
        near = [f for f in frames if abs((f.at - read.at).total_seconds()) <= 2]
        tracks = {t["track_id"] for f in near for t in f.payload["tracks"] if t["zone"] == "gate"}
        assert len(tracks) == 1, f"read at {read.at} has gate tracks {tracks}"


# ------------------------------------------------------------------ truth and faults
def _truth(msgs, kind):
    return [m.payload for m in msgs if _schema(m) == "sim.truth.v1" and m.payload["kind"] == kind]


def test_scripted_events_are_announced_in_truth(demo):
    _, msgs = demo
    events = {p["event"] for p in _truth(msgs, "scripted_event")}
    # lameness started before the 2-day window, so it is reported as an ongoing state
    assert {"demo-illness", "demo-heat", "demo-camera-dead", "demo-reader-dead"} <= events
    states = {(p["cow_id"], p["state"]) for p in _truth(msgs, "state_change")}
    assert {("4124", "fever"), ("4112", "in_heat"), ("4109", "lame")} <= states


def test_camera_dead_stops_frames_and_reports_offline(demo):
    sim, msgs = demo
    start, end = sim.anchor + timedelta(minutes=5), sim.anchor + timedelta(minutes=10)
    frames = [m for m in msgs if _schema(m) == "cow.observation.v1"]
    assert not [m for m in frames if start <= m.at < end]
    assert [m for m in frames if m.at >= end], "frames resume after the fault"
    offline = [
        m
        for m in msgs
        if _schema(m) == "device.status.v1"
        and m.payload["device_id"] == "cam1"
        and m.payload["status"] == "offline"
    ]
    assert offline and offline[0].payload["last_will"] is True and offline[0].retain
    assert offline[0].topic == "barn/site-dev/device/cam1/status/v1"


def test_reader_dead_stops_reads_and_heartbeats(demo):
    sim, msgs = demo
    start, end = sim.anchor + timedelta(minutes=12), sim.anchor + timedelta(minutes=17)
    feed = sim.sc.feed_reader
    in_window = [m for m in msgs if start <= m.at < end and m.payload.get("reader_id") == feed]
    assert not in_window
    statuses = [
        m
        for m in msgs
        if start <= m.at < end
        and _schema(m) == "device.status.v1"
        and m.payload["device_id"] == feed
    ]
    assert [m.payload["status"] for m in statuses] == ["offline"]
    assert statuses[0].topic == f"barn/site-dev/reader/{feed}/status/v1"


def test_background_faults_in_backfill():
    sim, msgs = run_sim(demo_scenario(backfill_days=12), live=timedelta(0))
    by_type = {f.type: f for f in sim.faults if f.scripted is None}
    assert set(by_type) == {
        "reader_dead",
        "wearable_dropout",
        "rfid_missed_reads",
        "rfid_duplicate_reads",
        "clock_drift",
    }

    drop = by_type["wearable_dropout"]
    readings = [
        m
        for m in msgs
        if _schema(m) == "sensor.reading.v1" and m.payload["device_id"] == drop.target
    ]
    assert not [m for m in readings if drop.start + timedelta(minutes=1) < m.at < drop.end]

    dup = by_type["rfid_duplicate_reads"]
    reads = [m for m in msgs if _schema(m) == "reader.event.v1" and dup.active(m.at)]
    keys = Counter((m.payload["tag_id"], m.payload["ts"]) for m in reads)
    assert any(n > 1 for n in keys.values()), "duplicates carry the same idempotency key"

    drift = by_type["clock_drift"]
    drifted = [
        m
        for m in msgs
        if _schema(m) == "sensor.reading.v1"
        and m.payload["device_id"] == drift.target
        and drift.active(m.at)
    ]
    assert drifted
    for m in drifted:
        assert m.payload["ts"] != m.at.isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ------------------------------------------------------------------ signals
def _wearable(msgs, cow_id, metric, start, end):
    out = []
    for m in msgs:
        if (
            _schema(m) == "sensor.reading.v1"
            and m.payload["device_id"] == f"wear-{cow_id}"
            and start <= m.at < end
        ):
            out += [r["value"] for r in m.payload["readings"] if r["metric"] == metric]
    return out


def _feed_minutes(msgs, tag, start, end):
    minutes = {
        m.at.replace(second=0, microsecond=0)
        for m in msgs
        if _schema(m) == "reader.event.v1" and m.payload["tag_id"] == tag and start <= m.at < end
    }
    return len(minutes)


def test_states_move_signals_against_the_counterfactual(demo, counterfactual):
    sim, msgs = demo
    _, base = counterfactual
    tags = {c.cow_id: c.tag_id for c in sim.herd}

    def compare(cow, metric, start, end):
        return (
            statistics.mean(_wearable(msgs, cow, metric, start, end)),
            statistics.mean(_wearable(base, cow, metric, start, end)),
        )

    fever = (sim.anchor - timedelta(hours=30), sim.anchor)
    temp, temp0 = compare("4124", "body_temp_c", *fever)
    assert temp > temp0 + 1.0
    rum, rum0 = compare("4124", "rumination_min", *fever)
    assert rum < rum0 * 0.75
    assert _feed_minutes(msgs, tags["4124"], *fever) < 0.7 * _feed_minutes(
        base, tags["4124"], *fever
    )

    heat = (sim.anchor - timedelta(hours=7), sim.anchor)
    act, act0 = compare("4112", "activity_index", *heat)
    assert act > act0 * 1.4

    lame = (sim.start, sim.anchor)
    lying, lying0 = compare("4109", "lying_min", *lame)
    assert lying > lying0 * 1.15
    act, act0 = compare("4109", "activity_index", *lame)
    assert act < act0 * 0.85


def test_heat_stress_moves_the_whole_herd():
    sim, msgs = run_sim(demo_scenario(backfill_days=12, events=()), live=timedelta(0))
    by_day = defaultdict(list)
    for m in msgs:
        if _schema(m) == "sensor.reading.v1" and m.payload["device_kind"] == "wearable":
            temp = next(r["value"] for r in m.payload["readings"] if r["metric"] == "body_temp_c")
            by_day[sim.weather.at(m.at).thi > 75].append(temp)
    assert statistics.mean(by_day[True]) > statistics.mean(by_day[False]) + 0.1
