"""Health counters, drift and the watchdog.

Counters come from the stored observations of one model in a window. The watchdog is the safety
net that needs no agent: it reports a model as tripped after repeated crashes or on output that
cannot be right, and the service disables that model at once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

MAX_TRACKS = 60  # more cows than this in one frame is nonsense for one camera
MAX_CONSECUTIVE_ERRORS = 3


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


@dataclass
class Watchdog:
    """Per-model failure memory. `tripped` models stay tripped until `reset`."""

    errors: dict[tuple[str, str], list[datetime]] = field(default_factory=dict)
    consecutive: dict[tuple[str, str], int] = field(default_factory=dict)
    tripped: dict[tuple[str, str], str] = field(default_factory=dict)  # key -> reason key

    def record_error(self, key: tuple[str, str], when: datetime) -> str | None:
        self.errors.setdefault(key, []).append(when)
        self.consecutive[key] = self.consecutive.get(key, 0) + 1
        if self.consecutive[key] >= MAX_CONSECUTIVE_ERRORS:
            return self._trip(key, "watchdog.repeated_errors")
        return None

    def record_ok(self, key: tuple[str, str]) -> None:
        self.consecutive[key] = 0

    def check_output(self, key: tuple[str, str], obs: dict[str, Any], caps: set[str]) -> str | None:
        """Trip on output that cannot be right. Returns the reason key if it tripped."""
        reason = _implausible(obs, caps)
        return self._trip(key, reason) if reason else None

    def reset(self, key: tuple[str, str]) -> None:
        self.tripped.pop(key, None)
        self.consecutive[key] = 0

    def _trip(self, key: tuple[str, str], reason: str) -> str:
        self.tripped.setdefault(key, reason)
        return reason


def _implausible(obs: dict[str, Any], caps: set[str]) -> str | None:
    tracks = obs["tracks"]
    if len(tracks) > MAX_TRACKS:
        return "watchdog.too_many_tracks"
    for t in tracks:
        x1, y1, x2, y2 = t["bbox"]
        if x2 <= x1 or y2 <= y1:
            return "watchdog.bad_bbox"
        if t["posture"]["label"] != "unknown" and "posture" not in caps:
            return "watchdog.undeclared_signal"
        b = t["behaviour"]["label"]
        if b != "none" and f"behaviour.{b}" not in caps:
            return "watchdog.undeclared_signal"
    return None


def counters(
    observations: list[dict[str, Any]],
    errors: list[datetime],
    start: datetime,
    end: datetime,
    rfid_present: float | None = None,
) -> dict[str, float | int]:
    """Counters for `model_health_result.counters` over [start, end]."""
    obs = [o for o in observations if start <= parse_ts(o["ts"]) <= end]
    out: dict[str, float | int] = {
        "frames": len({(o["cam_id"], o["frame_seq"]) for o in obs}),
        "errors": sum(start <= e <= end for e in errors),
    }
    latencies = [o["latency_ms"] for o in obs if "latency_ms" in o]
    if latencies:
        out["mean_latency_ms"] = round(sum(latencies) / len(latencies), 2)
    probs = [(parse_ts(o["ts"]), t["det_p"]) for o in obs for t in o["tracks"] if "det_p" in t]
    if probs:
        out["mean_det_p"] = round(sum(p for _, p in probs) / len(probs), 4)
        out["drift_score"] = _drift(probs, start, end)
    if obs and rfid_present:
        mean_tracks = sum(len(o["tracks"]) for o in obs) / len(obs)
        out["cow_count_vs_rfid_ratio"] = round(mean_tracks / rfid_present, 3)
    return out


def _drift(probs: list[tuple[datetime, float]], start: datetime, end: datetime) -> float:
    """Gap between the mean detection confidence in the second and first half of the window."""
    mid = start + (end - start) / 2
    first = [p for t, p in probs if t < mid]
    second = [p for t, p in probs if t >= mid]
    if not first or not second:
        return 0.0
    return round(abs(sum(second) / len(second) - sum(first) / len(first)), 4)
