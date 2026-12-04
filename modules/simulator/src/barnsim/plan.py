"""Timeline planning: latent-state episodes, fault windows and weather, fixed up front.

Everything here is decided before any message is generated, from the scenario seed, so the
same seed + scenario + anchor always gives the same timeline.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from barnsim.herd import SimCow
from barnsim.scenario import Scenario
from barnsim.timeutil import SITE_TZ, local_day, local_hour

LIVE_HORIZON = timedelta(days=60)  # how far past the anchor background episodes are planned


@dataclass(frozen=True)
class Episode:
    cow_id: str
    state: str
    start: datetime
    end: datetime
    scripted: str | None = None  # scripted event name, None for background

    def active(self, ts: datetime) -> bool:
        return self.start <= ts < self.end


@dataclass(frozen=True)
class FaultWindow:
    type: str
    target: str
    start: datetime
    end: datetime
    magnitude: float | None = None
    scripted: str | None = None

    def active(self, ts: datetime) -> bool:
        return self.start <= ts < self.end


@dataclass(frozen=True)
class Effects:
    """Multipliers on behaviour (1 = no change) and an additive body-temperature shift."""

    feed: float = 1.0  # chance of starting a feed visit
    meal: float = 1.0  # feed visit length
    lying: float = 1.0
    activity: float = 1.0
    walk: float = 1.0
    rumination: float = 1.0
    temp: float = 0.0
    mount: float = 0.0  # chance per camera frame of a mounting label while in view


# Illustrative directions from the brief (3.2), not measured magnitudes.
STATE_EFFECTS = {
    "in_heat": Effects(feed=0.75, meal=0.9, lying=0.55, activity=2.2, walk=2.5,
                       rumination=0.8, temp=0.3, mount=0.03),
    "fever": Effects(feed=0.5, meal=0.8, lying=1.35, activity=0.6, walk=0.6,
                     rumination=0.55, temp=1.4),
    "mastitis": Effects(feed=0.75, meal=0.9, lying=1.15, activity=0.8, walk=0.8,
                        rumination=0.75, temp=0.7),
    "lame": Effects(feed=0.7, meal=1.25, lying=1.5, activity=0.6, walk=0.4, rumination=0.95),
    "calving_soon": Effects(feed=0.85, lying=0.85, activity=1.3, walk=1.3, rumination=0.85,
                            temp=-0.4),
}  # fmt: skip

RAMP = timedelta(hours=3)  # effects grow over the first hours of an episode


def combined_effects(episodes: list[Episode], ts: datetime) -> Effects:
    feed = meal = lying = activity = walk = rumination = 1.0
    temp = mount = 0.0
    for ep in episodes:
        e = STATE_EFFECTS[ep.state]
        s = min(1.0, (ts - ep.start) / RAMP)
        feed *= 1 + (e.feed - 1) * s
        meal *= 1 + (e.meal - 1) * s
        lying *= 1 + (e.lying - 1) * s
        activity *= 1 + (e.activity - 1) * s
        walk *= 1 + (e.walk - 1) * s
        rumination *= 1 + (e.rumination - 1) * s
        temp += e.temp * s
        mount = max(mount, e.mount * s)
    return Effects(feed, meal, lying, activity, walk, rumination, temp, mount)


# ------------------------------------------------------------------ episodes
def plan_episodes(
    herd: list[SimCow], scenario: Scenario, start: datetime, anchor: datetime
) -> list[Episode]:
    horizon = anchor + LIVE_HORIZON
    episodes = [
        Episode(e.cow, e.state, anchor + e.at, anchor + e.at + e.duration, scripted=e.name)
        for e in scenario.events
        if e.state is not None
    ]
    scripted_cows = {e.cow_id for e in episodes}
    bg = scenario.background
    for cow in herd:
        if cow.cow_id in scripted_cows:
            continue  # keep scripted demo cows free of background noise
        rng = random.Random(f"episodes:{scenario.seed}:{cow.cow_id}")
        if (
            bg.heat_cycles
            and cow.status in ("lactating", "heifer")
            and not cow.pregnant_on(start.date())
        ):
            t = start + timedelta(days=rng.uniform(0, 21))
            while t < horizon:
                episodes.append(
                    Episode(cow.cow_id, "in_heat", t, t + timedelta(hours=rng.uniform(10, 20)))
                )
                t += timedelta(days=rng.gauss(21, 1))
        months = math.ceil((horizon - start) / timedelta(days=30))
        for m in range(months):
            block = start + timedelta(days=30 * m)
            if rng.random() < bg.illness_per_cow_month:
                onset = block + timedelta(days=rng.uniform(0, 30))
                state = rng.choice(("fever", "mastitis"))
                episodes.append(
                    Episode(cow.cow_id, state, onset, onset + timedelta(days=rng.uniform(2, 5)))
                )
            if rng.random() < bg.lameness_per_cow_month:
                onset = block + timedelta(days=rng.uniform(0, 30))
                episodes.append(
                    Episode(cow.cow_id, "lame", onset, onset + timedelta(days=rng.uniform(5, 14)))
                )
        calving = cow.expected_calving()
        if calving is not None:
            due = datetime.combine(calving, datetime.min.time(), SITE_TZ)
            if start <= due <= horizon:
                episodes.append(Episode(cow.cow_id, "calving_soon", due - timedelta(days=3), due))
    return sorted(episodes, key=lambda e: (e.start, e.cow_id, e.state))


# ------------------------------------------------------------------ faults
def plan_faults(
    herd: list[SimCow], scenario: Scenario, start: datetime, anchor: datetime
) -> list[FaultWindow]:
    faults = [
        FaultWindow(
            e.fault,
            e.target,
            anchor + e.at,
            anchor + e.at + e.duration,
            e.magnitude,
            scripted=e.name,
        )
        for e in scenario.events
        if e.fault is not None
    ]
    span = anchor - start
    if scenario.background.faults and span >= timedelta(days=10):
        rng = random.Random(f"faults:{scenario.seed}")

        def at(fraction: float) -> datetime:
            return start + span * fraction + timedelta(minutes=rng.uniform(0, 600))

        feed, cows = scenario.feed_reader, [c.device_id for c in herd]
        t = at(0.3)
        faults.append(FaultWindow("reader_dead", feed, t, t + timedelta(minutes=40)))
        t = at(0.5)
        faults.append(FaultWindow("wearable_dropout", rng.choice(cows), t, t + timedelta(hours=6)))
        t = at(0.7)
        faults.append(FaultWindow("rfid_missed_reads", feed, t, t + timedelta(hours=12), 0.3))
        t = at(0.8)
        faults.append(FaultWindow("rfid_duplicate_reads", feed, t, t + timedelta(hours=6), 0.1))
        t = at(0.9)
        faults.append(FaultWindow("clock_drift", rng.choice(cows), t, anchor, 4000))
    return sorted(faults, key=lambda f: (f.start, f.type, f.target))


# ------------------------------------------------------------------ weather
@dataclass(frozen=True)
class Weather:
    temp_c: float
    rh_pct: float
    thi: float
    stress: float  # 0 (none) .. 1 (strong heat stress), moves the whole herd


def thi(temp_c: float, rh_pct: float) -> float:
    """Temperature-humidity index (NRC 1971 form)."""
    return (1.8 * temp_c + 32) - (0.55 - 0.0055 * rh_pct) * (1.8 * temp_c - 26)


class WeatherPlan:
    """Daily mean temperature with a few heat-stress days; a smooth daily curve on top."""

    def __init__(self, scenario: Scenario, start: datetime, anchor: datetime) -> None:
        self._seed = scenario.seed
        rng = random.Random(f"weather:{scenario.seed}")
        first, last = local_day(start), local_day(anchor)
        days = list(range(first + 1, max(first + 2, last - 1)))
        n = min(scenario.background.heat_stress_days, len(days))
        self._hot = set(rng.sample(days, n)) if n else set()

    def at(self, ts: datetime) -> Weather:
        day = local_day(ts)
        rng = random.Random(f"weather:{self._seed}:{day}")
        mean = rng.uniform(31, 34) if day in self._hot else rng.uniform(12, 19)
        hour = local_hour(ts)
        temp = mean + 5 * math.sin((hour - 9) / 24 * 2 * math.pi)
        rh = max(25.0, min(95.0, 70 - 1.5 * (temp - mean) + rng.uniform(-5, 5)))
        index = thi(temp, rh)
        return Weather(
            round(temp, 1), round(rh, 1), round(index, 1), max(0.0, min(1.0, (index - 72) / 8))
        )
