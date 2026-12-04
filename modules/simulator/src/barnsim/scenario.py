"""Scenario files (YAML). Built-in scenarios live in barnsim/scenarios/; see README for keys."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import timedelta
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from barnsim.timeutil import parse_duration

STATES = ("in_heat", "lame", "fever", "mastitis", "calving_soon")
FAULTS = (
    "rfid_missed_reads",
    "rfid_duplicate_reads",
    "reader_dead",
    "wearable_dropout",
    "camera_dead",
    "clock_drift",
    "track_id_switch",
)


@dataclass(frozen=True)
class Rates:
    read_interval_s: int = 30  # one aggregated feed-fence read per tag per interval
    wearable_interval_s: int = 900  # wearable summary window
    env_interval_s: int = 900
    camera_fps: float = 1.0
    camera_backfill_hours: float = 0  # camera frames before the anchor (track_obs keeps 3 days)
    heartbeat_interval_s: int = 30  # live only; backfill sends status changes only
    baseline_miss_rate: float = 0.02  # RFID reads lost even without a fault


@dataclass(frozen=True)
class Background:
    heat_cycles: bool = True
    illness_per_cow_month: float = 0.02
    lameness_per_cow_month: float = 0.02
    faults: bool = True  # a few random faults inside the backfill window
    heat_stress_days: int = 3


@dataclass(frozen=True)
class ScriptedEvent:
    """A state or fault at a known offset from the anchor (the moment live time starts)."""

    name: str
    at: timedelta
    duration: timedelta
    state: str | None = None
    cow: str | None = None
    fault: str | None = None
    target: str | None = None
    magnitude: float | None = None


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    seed: int = 42
    site_id: str = "site-dev"
    backfill_days: float = 30
    herd_size: int = 40
    herd_seed: int = 42
    cam_id: str = "cam1"
    feed_reader: str = "reader-feed-1"
    gate_reader: str = "reader-gate-1"
    env_sensor: str = "env-barn-1"
    rates: Rates = field(default_factory=Rates)
    background: Background = field(default_factory=Background)
    events: tuple[ScriptedEvent, ...] = ()


def _build(cls, data: dict[str, Any] | None, where: str):
    data = dict(data or {})
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
    return cls(**data)


def _event(raw: dict[str, Any], i: int) -> ScriptedEvent:
    where = f"events[{i}]"
    raw = dict(raw)
    for key in ("at", "duration"):
        if key not in raw:
            raise ValueError(f"{where}: '{key}' is required")
    raw["at"] = parse_duration(raw["at"])
    raw["duration"] = parse_duration(raw["duration"])
    state, fault = raw.get("state"), raw.get("fault")
    if (state is None) == (fault is None):
        raise ValueError(f"{where}: give exactly one of 'state' or 'fault'")
    if state is not None and (state not in STATES or not raw.get("cow")):
        raise ValueError(f"{where}: state must be one of {STATES} and needs 'cow'")
    if fault is not None and (fault not in FAULTS or not raw.get("target")):
        raise ValueError(f"{where}: fault must be one of {FAULTS} and needs 'target'")
    if raw["duration"] <= timedelta(0):
        raise ValueError(f"{where}: duration must be positive")
    raw.setdefault("name", f"{state or fault}-{i}")
    if raw.get("cow") is not None:
        raw["cow"] = str(raw["cow"])
    return _build(ScriptedEvent, raw, where)


def parse_scenario(data: dict[str, Any]) -> Scenario:
    data = dict(data)
    if "scenario_id" not in data:
        raise ValueError("scenario: 'scenario_id' is required")
    data["rates"] = _build(Rates, data.get("rates"), "rates")
    data["background"] = _build(Background, data.get("background"), "background")
    data["events"] = tuple(_event(e, i) for i, e in enumerate(data.get("events") or []))
    return _build(Scenario, data, "scenario")


def builtin_scenarios() -> list[str]:
    files = resources.files("barnsim").joinpath("scenarios").iterdir()
    return sorted(f.name.removesuffix(".yaml") for f in files if f.name.endswith(".yaml"))


def load_scenario(name_or_path: str) -> Scenario:
    """A built-in name ('demo', 'baseline') or a path to a YAML file."""
    path = Path(name_or_path)
    if path.suffix in (".yaml", ".yml") and path.exists():
        text = path.read_text(encoding="utf-8")
    elif name_or_path in builtin_scenarios():
        res = resources.files("barnsim").joinpath("scenarios", f"{name_or_path}.yaml")
        text = res.read_text(encoding="utf-8")
    else:
        raise ValueError(
            f"scenario {name_or_path!r} not found (built-in: {', '.join(builtin_scenarios())})"
        )
    return parse_scenario(yaml.safe_load(text))
