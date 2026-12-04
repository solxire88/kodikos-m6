"""CLI, run modes, pacing, sinks, scenario parsing and records export."""

from __future__ import annotations

import csv
import json
from datetime import timedelta

import pytest

from barn_testkit.herd import sample_herd
from barn_testkit.mqtt import FakeBroker
from barnsim import __version__
from barnsim.engine import Simulator
from barnsim.herd import build_herd
from barnsim.main import main
from barnsim.records import COLUMNS, export_records
from barnsim.runner import run
from barnsim.scenario import load_scenario, parse_scenario
from barnsim.sinks import ListSink
from tests.conftest import ANCHOR, demo_scenario

INGEST_WILDCARDS = [  # contracts/mqtt/topics.md
    "barn/+/cam/+/obs/v1",
    "barn/+/reader/+/read/v1",
    "barn/+/reader/+/status/v1",
    "barn/+/device/+/reading/v1",
    "barn/+/device/+/status/v1",
    "barn/+/health/+/v1",
    "barn/+/sim/truth/v1",
]


def test_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == __version__


def test_list_scenarios(capsys):
    assert main(["scenarios"]) == 0
    assert "demo: 5 scripted events" in capsys.readouterr().out


def test_dry_run_backfill_writes_json_lines(tmp_path):
    scenario = tmp_path / "tiny.yaml"
    scenario.write_text("scenario_id: tiny\nbackfill_days: 0.1\n", encoding="utf-8")
    out = tmp_path / "out.jsonl"
    code = main(
        [
            "run",
            "--mode",
            "backfill",
            "--scenario",
            str(scenario),
            "--anchor",
            "2026-12-04T08:00:00Z",
            "--dry-run",
            str(out),
            "--validate",
        ]
    )
    assert code == 0
    lines = [json.loads(line) for line in out.open(encoding="utf-8")]
    assert len(lines) > 500
    assert set(lines[0]) == {"topic", "retain", "payload"}
    assert {line["payload"]["source"] for line in lines} == {"sim"}


def test_bad_scenario_is_a_clean_error(capsys):
    assert main(["run", "--scenario", "nope", "--dry-run", "/dev/null"]) == 2


def test_backfill_mode_stops_at_anchor():
    sim = Simulator(demo_scenario(backfill_days=0.1), ANCHOR)
    sink = ListSink()
    run(sim, sink, "backfill")
    assert sink.messages
    assert max(m.at for m in sink.messages) < ANCHOR


def test_demo_mode_paces_live_to_the_clock_and_fires_faults_on_time():
    sim = Simulator(demo_scenario(backfill_days=0.05), ANCHOR)
    now = [ANCHOR]
    slept = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += timedelta(seconds=seconds)

    sink = ListSink()
    run(sim, sink, "demo", duration=timedelta(minutes=13), clock=lambda: now[0], sleep=sleep)
    assert sum(slept) == pytest.approx(13 * 60, abs=60)
    faults = [m for m in sink.messages if m.payload.get("kind") == "fault_injected"]
    assert [(f.payload["fault"]["type"], f.at - ANCHOR) for f in faults] == [
        ("camera_dead", timedelta(minutes=5)),
        ("reader_dead", timedelta(minutes=12)),
    ]


def test_live_mode_starts_at_anchor_and_reports_ongoing_states():
    sim = Simulator(demo_scenario(), ANCHOR, start=ANCHOR)
    sink = ListSink()
    run(sim, sink, "live", duration=timedelta(minutes=2), wait=False)
    assert min(m.at for m in sink.messages) == ANCHOR
    ongoing = {
        m.payload["cow_id"]
        for m in sink.messages
        if m.payload.get("kind") == "state_change" and m.at == ANCHOR
    }
    assert {"4124", "4112", "4109"} <= ongoing


def test_stopping_marks_every_device_offline():
    sim = Simulator(demo_scenario(backfill_days=0.05), ANCHOR)
    sink = ListSink()
    run(sim, sink, "backfill")
    tail = sink.messages[-(len(sim.devices()) + 1) :]
    statuses = {m.payload["device_id"]: m.payload for m in tail if "device_id" in m.payload}
    assert set(statuses) == {d for d, _ in sim.devices()}
    assert {(p["status"], p["last_will"]) for p in statuses.values()} == {("offline", True)}
    assert all(m.retain for m in tail)
    assert tail[-1].payload["schema"] == "system.health.v1"
    assert tail[-1].payload["status"] == "down"


def test_every_topic_matches_an_ingest_subscription(demo):
    _, msgs = demo
    broker = FakeBroker()
    received = []
    for pattern in INGEST_WILDCARDS:
        broker.subscribe(pattern, lambda topic, payload: received.append(topic))
    for m in msgs:
        broker.publish(m.topic, m.payload, retain=m.retain)
    assert len(received) == len(msgs)


# ------------------------------------------------------------------ scenarios
def test_builtin_scenarios_load():
    for name in ("demo", "baseline", "quiet"):
        assert load_scenario(name).scenario_id == name


@pytest.mark.parametrize(
    "bad",
    [
        {"scenario_id": "x", "colour": "red"},
        {"scenario_id": "x", "events": [{"at": "1h", "duration": "1h"}]},
        {
            "scenario_id": "x",
            "events": [{"at": "1h", "duration": "1h", "state": "happy", "cow": "4100"}],
        },
        {"scenario_id": "x", "events": [{"at": "1h", "duration": "1h", "fault": "camera_dead"}]},
        {
            "scenario_id": "x",
            "events": [{"at": "soon", "duration": "1h", "fault": "camera_dead", "target": "cam1"}],
        },
        {"scenario_id": "x", "rates": {"camera_fps": 1, "fps": 2}},
    ],
)
def test_bad_scenarios_are_rejected(bad):
    with pytest.raises(ValueError):
        parse_scenario(bad)


# ------------------------------------------------------------------ records
def test_records_export(tmp_path):
    paths = export_records(build_herd(), tmp_path)
    assert sorted(p.name for p in paths) == ["cows.csv", "health.csv", "repro.csv", "tags.csv"]
    rows = {p.stem: list(csv.DictReader(p.open(encoding="utf-8"))) for p in paths}
    for kind, data in rows.items():
        assert list(data[0]) == COLUMNS[kind]
    assert len(rows["cows"]) == 40
    seeded = {c.farm_number: c.uhf_tag for c in sample_herd(40, seed=42)}
    assert {r["farm_number"]: r["tag_id"] for r in rows["tags"]} == seeded
    assert len(rows["repro"]) == sum(len(c.repro_events) for c in sample_herd(40, seed=42))
    assert rows["health"], "some treatment history"
    assert export_records(build_herd(), tmp_path / "again") and (
        (tmp_path / "again" / "health.csv").read_text() == (tmp_path / "health.csv").read_text()
    )
