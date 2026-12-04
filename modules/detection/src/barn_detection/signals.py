"""Window values, personal baselines and herd-corrected robust z-scores (brief 3.4).

A *window* is a few hours aligned to site-local midnight; a *bucket* is the window's place in
the day. For one cow and signal the baseline of a window is the median and MAD of the same
bucket on each of the previous days, ignoring days with too little coverage and days the cow
was already flagged. z = (value - median) / sigma with sigma = 1.4826 * MAD, floored.
The herd correction subtracts the herd's median z for the same window.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

MAD_SCALE = 1.4826


@dataclass(frozen=True)
class WindowRow:
    cow_id: str
    signal: str
    start: datetime  # UTC
    value: float  # sums are rescaled to the full window by coverage
    coverage: float  # 0..1


@dataclass(frozen=True)
class Baseline:
    median: float
    sigma: float
    days: int


@dataclass(frozen=True)
class Dev:
    """One window of one signal, compared with the cow's own baseline."""

    start: datetime
    value: float
    median: float
    sigma: float
    z: float  # robust z, clipped
    coverage: float
    herd: float = 0.0  # herd median z subtracted for this window

    @property
    def zc(self) -> float:
        return self.z - self.herd


class Signals:
    def __init__(self, rules: dict[str, Any], coverage_min: float):
        self.rules = rules
        self.coverage_min = coverage_min
        self.window = timedelta(hours=int(rules["window_h"]))
        self.tz = ZoneInfo(rules.get("timezone", "UTC"))
        self.base_days = int(rules["baseline"]["days"])
        self.min_days = int(rules["baseline"]["min_days"])
        self.z_clip = float(rules["baseline"]["z_clip"])
        self.herd_min = int(rules["herd"]["min_cows"])
        self.specs: dict[str, dict[str, Any]] = rules["signals"]
        self.values: dict[tuple[str, str], dict[datetime, tuple[float, float]]] = defaultdict(dict)
        self.flagged: dict[str, set[date]] = defaultdict(set)  # cow -> local days with an alert
        self.blackout: set[tuple[str, datetime]] = set()  # (signal, window) unusable herd-wide
        self._dev: dict[tuple[str, str, datetime], Dev | None] = {}
        self._herd: dict[tuple[str, datetime], float] = {}
        self._base: dict[tuple[str, str, datetime], Baseline | None] = {}
        self._sb: dict[tuple[datetime, int], tuple[datetime, date]] = {}  # pure: kept for good

    # ------------------------------------------------------------------ window arithmetic
    def floor(self, ts: datetime) -> datetime:
        local = ts.astimezone(self.tz)
        h = (local.hour // (self.window.seconds // 3600)) * (self.window.seconds // 3600)
        return local.replace(hour=h, minute=0, second=0, microsecond=0).astimezone(UTC)

    def local_day(self, ts: datetime) -> date:
        return ts.astimezone(self.tz).date()

    def same_bucket(self, start: datetime, days_back: int) -> datetime:
        return self._bucket(start, days_back)[0]

    def _bucket(self, start: datetime, days_back: int) -> tuple[datetime, date]:
        """The same window `days_back` days earlier (wall-clock, so DST-safe) and its day."""
        key = (start, days_back)
        if key not in self._sb:
            local = start.astimezone(self.tz) - timedelta(days=days_back)
            self._sb[key] = (local.astimezone(UTC), local.date())
        return self._sb[key]

    def windows_per_day(self) -> int:
        return 24 // (self.window.seconds // 3600)

    # ------------------------------------------------------------------ data
    def load(self, rows: list[WindowRow]) -> None:
        for r in rows:
            self.values[(r.cow_id, r.signal)][r.start] = (r.value, r.coverage)
        self.invalidate()

    def invalidate(self) -> None:
        """Drop everything derived from values or flagged days (the geometry cache stays)."""
        self._dev.clear()
        self._herd.clear()
        self._base.clear()

    def set_flagged(self, flagged: dict[str, set[date]]) -> None:
        """Days (per cow) with an alert; they are left out of that cow's baseline."""
        self.flagged = defaultdict(set, flagged)
        self.invalidate()

    def forget_before(self, ts: datetime) -> None:
        for series in self.values.values():
            for start in [s for s in series if s < ts]:
                del series[start]

    def cows(self) -> set[str]:
        return {cow for cow, _ in self.values}

    # ------------------------------------------------------------------ baseline and z
    def baseline(self, cow: str, signal: str, start: datetime) -> Baseline | None:
        key = (cow, signal, start)
        if key not in self._base:
            self._base[key] = self._compute_baseline(cow, signal, start)
        return self._base[key]

    def _compute_baseline(self, cow: str, signal: str, start: datetime) -> Baseline | None:
        series = self.values.get((cow, signal), {})
        flagged = self.flagged.get(cow, set())
        history = []
        for k in range(1, self.base_days + 1):
            when, day = self._bucket(start, k)
            got = series.get(when)
            if got is None or got[1] < self.coverage_min or day in flagged:
                continue
            history.append(got[0])
        if len(history) < self.min_days:
            return None
        med = median(history)
        mad = median(abs(v - med) for v in history)
        spec = self.specs[signal]
        sigma = max(MAD_SCALE * mad, float(spec["sigma_abs"]), float(spec["sigma_rel"]) * abs(med))
        return Baseline(med, sigma, len(history))

    def dev(self, cow: str, signal: str, start: datetime) -> Dev | None:
        """The window's deviation, or None when there is no usable value or baseline."""
        key = (cow, signal, start)
        if key not in self._dev:
            self._dev[key] = self._compute_dev(cow, signal, start)
        return self._dev[key]

    def _compute_dev(self, cow: str, signal: str, start: datetime) -> Dev | None:
        if (signal, start) in self.blackout:
            return None
        got = self.values.get((cow, signal), {}).get(start)
        if got is None or got[1] < self.coverage_min:
            return None  # missing is not zero; low coverage never counts
        base = self.baseline(cow, signal, start)
        if base is None:
            return None
        z = max(-self.z_clip, min(self.z_clip, (got[0] - base.median) / base.sigma))
        return Dev(start, got[0], base.median, base.sigma, z, got[1], self.herd_dev(signal, start))

    def herd_dev(self, signal: str, start: datetime) -> float:
        """Median z of all cows in this window (0 when too few cows to say)."""
        key = (signal, start)
        if key not in self._herd:
            zs = []
            for cow, sig in self.values:
                if sig != signal:
                    continue
                d = self._raw_dev(cow, signal, start)
                if d is not None:
                    zs.append(d)
            self._herd[key] = median(zs) if len(zs) >= self.herd_min else 0.0
        return self._herd[key]

    def _raw_dev(self, cow: str, signal: str, start: datetime) -> float | None:
        if (signal, start) in self.blackout:
            return None
        got = self.values.get((cow, signal), {}).get(start)
        if got is None or got[1] < self.coverage_min:
            return None
        base = self.baseline(cow, signal, start)
        if base is None:
            return None
        return max(-self.z_clip, min(self.z_clip, (got[0] - base.median) / base.sigma))

    def herd_cows_with_value(self, signal: str, start: datetime) -> int:
        return sum(
            1
            for (cow, sig), s in self.values.items()
            if sig == signal and (v := s.get(start)) is not None and v[1] >= self.coverage_min
        )
