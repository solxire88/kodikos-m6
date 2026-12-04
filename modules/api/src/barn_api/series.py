"""Signal time series and the cow's personal baseline band.

`cow_feature_1min` stores seconds (`*_s`) for time metrics and plain counts or indices for
the rest. The contract speaks in minutes, so `feeding_s` becomes `feeding_min` here.
Gaps stay gaps: a missing bucket is simply absent, never zero.

The band is the mean of the same cow's earlier values plus or minus two standard deviations
(same hour of day for hourly buckets, the previous days for daily ones). It is a plain
statistic for display. Detection's own baseline, stored in an alert's evidence, is the one
that raises alerts.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta

from barn_api.errors import ApiError


@dataclass(frozen=True)
class MetricSpec:
    stored: str | None  # metric name in cow_feature_1min; None = every metric (coverage)
    aggregate: str  # sum_value or avg_value in the rollups
    scale: float
    unit: str


METRICS: dict[str, MetricSpec] = {
    "feeding_min": MetricSpec("feeding_s", "sum_value", 1 / 60, "min"),
    "lying_min": MetricSpec("lying_s", "sum_value", 1 / 60, "min"),
    "rumination_min": MetricSpec("rumination_s", "sum_value", 1 / 60, "min"),
    "feed_visits": MetricSpec("feed_visits", "sum_value", 1.0, "count"),
    "steps": MetricSpec("steps", "sum_value", 1.0, "count"),
    "activity_index": MetricSpec("activity_index", "avg_value", 1.0, "index"),
    "body_temp_c": MetricSpec("body_temp_c", "avg_value", 1.0, "celsius"),
    "coverage": MetricSpec(None, "avg_value", 1.0, "ratio"),
}


@dataclass(frozen=True)
class BucketSpec:
    table: str
    ts_column: str
    step: timedelta


BUCKETS: dict[str, BucketSpec] = {
    "1m": BucketSpec("cow_feature_1min", "ts", timedelta(minutes=1)),
    "1h": BucketSpec("cow_feature_1h", "bucket", timedelta(hours=1)),
    "1d": BucketSpec("cow_feature_1d", "bucket", timedelta(days=1)),
}

BASELINE_DAYS = 14
MIN_BASELINE_POINTS = 5
BAND_SD = 2.0
MAX_POINTS = 5000


def value_column(metric: str, bucket: str) -> str:
    """SQL column holding the metric's value in the bucket's table."""
    if metric == "coverage":
        return "coverage"
    return "value" if bucket == "1m" else METRICS[metric].aggregate


def check_window(bucket: str, start: datetime, end: datetime) -> None:
    if end <= start:
        raise ApiError(422, "error.series.bad_window")
    if (end - start) / BUCKETS[bucket].step > MAX_POINTS:
        raise ApiError(422, "error.series.window_too_large", {"max_points": MAX_POINTS})


def baseline_band(
    history: dict[datetime, float], ts: datetime, bucket: str
) -> tuple[float, float] | None:
    """Band for the bucket at `ts` from the cow's earlier values, or None with too few."""
    if bucket == "1m":
        return None
    days = (ts - timedelta(days=d) for d in range(1, BASELINE_DAYS + 1))
    # Hourly: the same hour on earlier days. Daily: the earlier days themselves.
    sample = [history[t] for t in days if t in history]
    if len(sample) < MIN_BASELINE_POINTS:
        return None
    mean = statistics.fmean(sample)
    sd = statistics.pstdev(sample)
    return mean - BAND_SD * sd, mean + BAND_SD * sd
