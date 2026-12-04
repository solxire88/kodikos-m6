"""Rule evaluation: does a cow's herd-corrected deviation match a rule right now?

Pure functions over `Signals`. A signal "holds" when the period z (windows in the horizon,
combined as sum(z)/sqrt(n)) passes the threshold in its direction AND the raw change is large
enough to matter. A rule holds when all `must` signals hold and at least `any_of.min` of the
rest do. Persistence and hysteresis are handled by calling `evaluate` at earlier times and
with a relaxed `ratio` (see engine.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from barn_detection.signals import Dev, Signals

BAND_Z = 2.0  # the "normal for this cow" band is the baseline median +- 2 sigma of the mean
SCORE_CAP = 10.0


@dataclass(frozen=True)
class SignalResult:
    signal: str
    dir: str
    holds: bool
    z: float  # period z, herd-corrected
    value: float  # mean window value (per day for sums)
    low: float
    high: float
    delta: float
    herd: float
    coverage: float
    n: int
    window_from: datetime
    window_to: datetime


@dataclass
class RuleResult:
    rule: str
    holds: bool
    results: list[SignalResult] = field(default_factory=list)  # every spec that had data
    held: list[SignalResult] = field(default_factory=list)
    mounting: bool = False

    @property
    def n_signals(self) -> int:
        return len(self.held) + (1 if self.mounting else 0)

    @property
    def score(self) -> float:
        return round(
            sum(min(abs(r.z), SCORE_CAP) for r in self.held) + (2.0 if self.mounting else 0.0), 2
        )


def last_complete_window(sig: Signals, at: datetime) -> datetime:
    return sig.floor(at) - sig.window


@dataclass(frozen=True)
class Period:
    z: float
    value: float
    centre: float
    sigma: float  # of the mean
    herd: float
    coverage: float
    n: int
    start: datetime
    end: datetime
    zcs: tuple[float, ...]  # herd-corrected z of each window, newest first


def period(
    sig: Signals, cow: str, signal: str, at: datetime, horizon_h: float, min_windows: int
) -> Period | None:
    """The windows of the horizon combined: z = sum(z) / sqrt(n)."""
    n_total = max(1, int(horizon_h * 3600 // sig.window.total_seconds()))
    last = last_complete_window(sig, at)
    devs: list[Dev] = []
    for i in range(n_total):
        d = sig.dev(cow, signal, last - i * sig.window)
        if d is not None:
            devs.append(d)
    if len(devs) < min_windows:
        return None
    n = len(devs)
    scale = sig.windows_per_day() if sig.specs[signal]["kind"] == "sum" else 1.0
    return Period(
        z=sum(d.zc for d in devs) / math.sqrt(n),
        value=sum(d.value for d in devs) / n * scale,
        centre=sum(d.median for d in devs) / n * scale,
        sigma=math.sqrt(sum(d.sigma**2 for d in devs)) / n * scale,
        herd=sum(d.herd for d in devs) / n,
        coverage=sum(d.coverage for d in devs) / n,
        n=n,
        start=min(d.start for d in devs),
        end=max(d.start for d in devs) + sig.window,
        zcs=tuple(d.zc for d in devs),
    )  # fmt: skip


def check_signal(
    sig: Signals, cow: str, spec: dict[str, Any], at: datetime, rule: dict, ratio: float
) -> SignalResult | None:
    p = period(sig, cow, spec["signal"], at, rule["horizon_h"], rule["min_windows"])
    if p is None:
        return None
    delta = p.value - p.centre
    sign = 1.0 if spec["dir"] == "up" else -1.0
    need_z = float(spec["z"]) * ratio
    need_d = float(spec.get("min_delta", 0.0)) * ratio
    # sustained: enough single windows lean the same way, so one big burst cannot carry it
    sustain = rule.get("sustain") or {}
    lean = float(sustain.get("z", 0.0)) * ratio
    share = sum(1 for z in p.zcs if sign * z >= lean) / p.n
    sustained = share >= float(sustain.get("fraction", 0.0))
    holds = sign * p.z >= need_z and sign * delta >= need_d and sustained
    return SignalResult(
        spec["signal"], spec["dir"], holds, round(p.z, 2), round(p.value, 2),
        round(p.centre - BAND_Z * p.sigma, 2), round(p.centre + BAND_Z * p.sigma, 2),
        round(delta, 2), round(p.herd, 2), round(p.coverage, 2), p.n, p.start, p.end,
    )  # fmt: skip


def evaluate(
    sig: Signals, name: str, rule: dict, cow: str, at: datetime, ratio: float = 1.0,
    mounting: bool = False,
) -> RuleResult:  # fmt: skip
    out = RuleResult(name, False, mounting=mounting)
    must_ok = True
    for spec in rule.get("must", []):
        r = check_signal(sig, cow, spec, at, rule, ratio)
        if r is None:
            must_ok = False
            continue
        out.results.append(r)
        if r.holds:
            out.held.append(r)
        else:
            must_ok = False
    any_of = rule.get("any_of")
    any_ok = True
    if any_of:
        count = 1 if mounting else 0
        for spec in any_of["signals"]:
            r = check_signal(sig, cow, spec, at, rule, ratio)
            if r is None:
                continue
            out.results.append(r)
            if r.holds:
                out.held.append(r)
                count += 1
        any_ok = count >= int(any_of["min"])
        # some conditions share signals with others (a lame cow also eats less and moves less):
        # at least one signal that tells them apart must be among those that hold
        need = any_of.get("require_one_of")
        if need and not any(r.signal in need for r in out.held):
            any_ok = False
    out.holds = must_ok and any_ok and bool(out.held)
    return out


def severity(rule: dict, result: RuleResult) -> str:
    held = {r.signal for r in result.held}
    for tier in rule["severity"]:
        if result.n_signals >= int(tier["min_signals"]) and set(tier.get("requires", [])) <= held:
            return tier["level"]
    return rule["severity"][-1]["level"]


def evidence_items(rule: dict, result: RuleResult) -> list[dict[str, Any]]:
    hours = rule["horizon_h"]
    days = max(1, round(hours / 24))
    items = []
    for r in result.held:
        items.append({
            "signal": r.signal, "value": r.value, "baseline_low": r.low, "baseline_high": r.high,
            "z": r.z, "herd_correction": r.herd, "coverage": r.coverage,
            "window_from": iso(r.window_from), "window_to": iso(r.window_to),
            "label": {"key": f"evidence.{r.signal}_{r.dir}",
                      "params": {"hours": hours, "days": days}},
        })  # fmt: skip
    return items


def reasons(rule: dict, result: RuleResult) -> list[dict[str, Any]]:
    hours = rule["horizon_h"]
    days = max(1, round(hours / 24))
    out = [
        {"key": f"alert.reason.{r.signal}_{r.dir}",
         "params": {"hours": hours, "days": days, "z": abs(r.z)}}
        for r in result.held
    ]  # fmt: skip
    if result.mounting:
        out.append({"key": "alert.reason.mounting_seen", "params": {"hours": hours}})
    return out


def iso(ts: datetime) -> str:
    return ts.isoformat(timespec="seconds").replace("+00:00", "Z")


def relaxed_holds(
    sig: Signals, name: str, rule: dict, cow: str, at: datetime, mounting: bool = False
) -> bool:
    """Hysteresis: does the rule still hold at a fraction of its thresholds, at any sample over
    the last `clear_h` hours? Sampled once per window."""
    ratio = float(rule.get("clear_ratio", 0.5))
    steps = int(rule.get("clear_h", 0) * 3600 // sig.window.total_seconds())
    for i in range(steps + 1):
        t = at - i * sig.window
        if evaluate(sig, name, rule, cow, t, ratio, mounting and i == 0).holds:
            return True
    return False


def holds_persistently(
    sig: Signals, name: str, rule: dict, cow: str, at: datetime, mounting: bool = False
) -> RuleResult | None:
    """The result now, if it also held `persist_h` earlier; else None."""
    now = evaluate(sig, name, rule, cow, at, 1.0, mounting)
    if not now.holds:
        return None
    persist = float(rule.get("persist_h", 0))
    if persist > 0:
        before = evaluate(sig, name, rule, cow, at - timedelta(hours=persist))
        if not before.holds:
            return None
    return now
