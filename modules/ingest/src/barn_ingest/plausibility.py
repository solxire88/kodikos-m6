"""Ingest's own plausibility flag for sensor readings (brief 4.1).

Implausible values are stored with plausible = false and kept out of features; they are
never dropped. The device's own `quality` is stored separately and not consulted here.
"""

from __future__ import annotations

# metric -> (low, high), inclusive. None means unbounded on that side.
RANGES: dict[str, tuple[float | None, float | None]] = {
    "body_temp_c": (35.0, 42.0),
    "activity_index": (0.0, None),
    "steps": (0.0, None),
    "battery_pct": (0.0, 100.0),
    "ambient_temp_c": (-30.0, 60.0),
    "ambient_rh_pct": (0.0, 100.0),
    "thi": (0.0, 120.0),
}
# Minutes of something within the reading's window cannot exceed the window.
MINUTES_IN_WINDOW = {"rumination_min", "lying_min"}


def plausible(metric: str, value: float, window_s: int | None = None) -> bool:
    if value != value or value in (float("inf"), float("-inf")):
        return False
    if metric in MINUTES_IN_WINDOW:
        limit = window_s / 60 if window_s else 1440.0
        return 0.0 <= value <= limit
    low, high = RANGES.get(metric, (None, None))
    return (low is None or value >= low) and (high is None or value <= high)
