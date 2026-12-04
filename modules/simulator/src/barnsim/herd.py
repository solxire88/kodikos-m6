"""Simulated herd: the shared sample herd plus per-cow personalities and devices.

Cows and tags come from barn_testkit.herd.sample_herd, the same call modules/db uses for
its seed, so every tag read resolves to a seeded cow. Wearables are 'wear-<cow_id>'.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from barn_testkit.herd import SampleCow, sample_herd

GESTATION_DAYS = 283


def wearable_id(cow_id: str) -> str:
    return f"wear-{cow_id}"


@dataclass(frozen=True)
class Personality:
    """Per-cow baseline: each cow differs from the herd, and that is what baselines learn."""

    feed_drive: float  # multiplier on the chance of starting a feed visit
    meal_minutes: float  # mean feed visit length
    lying_drive: float  # multiplier on the chance of lying down
    activity: float  # baseline activity index level
    body_temp_c: float  # baseline body temperature
    rumination: float  # rumination minutes per hour when not eating
    noise: float  # day-to-day variance scale


@dataclass(frozen=True)
class SimCow:
    cow_id: str
    farm_number: str
    name: str
    breed: str
    birth_date: date
    status: str
    tag_id: str
    device_id: str
    slot: int  # preferred feed-fence position 0..n-1
    personality: Personality
    last_calving: date | None
    last_insemination: date | None
    repro_events: tuple[dict, ...]

    @property
    def lactating(self) -> bool:
        return self.status == "lactating"

    def pregnant_on(self, day: date) -> bool:
        """Assume an insemination more than 30 days old held (records have no checks yet)."""
        return self.last_insemination is not None and (day - self.last_insemination).days > 30

    def expected_calving(self) -> date | None:
        if self.last_insemination is None:
            return None
        return self.last_insemination + timedelta(days=GESTATION_DAYS)


def _personality(rng: random.Random) -> Personality:
    return Personality(
        feed_drive=rng.uniform(0.75, 1.3),
        meal_minutes=rng.uniform(14, 26),
        lying_drive=rng.uniform(0.8, 1.2),
        activity=rng.uniform(35, 55),
        body_temp_c=rng.gauss(38.6, 0.15),
        rumination=rng.uniform(22, 32),
        noise=rng.uniform(0.6, 1.4),
    )


def _from_sample(c: SampleCow, slot: int, seed: int) -> SimCow:
    rng = random.Random(f"personality:{seed}:{c.cow_id}")
    dates = {}
    for e in c.repro_events:
        dates.setdefault(e["kind"], []).append(date.fromisoformat(e["event_date"]))
    return SimCow(
        cow_id=c.cow_id,
        farm_number=c.farm_number,
        name=c.name,
        breed=c.breed,
        birth_date=c.birth_date,
        status=c.status,
        tag_id=c.uhf_tag,
        device_id=wearable_id(c.cow_id),
        slot=slot,
        personality=_personality(rng),
        last_calving=max(dates["calving"]) if "calving" in dates else None,
        last_insemination=max(dates["insemination"]) if "insemination" in dates else None,
        repro_events=tuple(c.repro_events),
    )


def build_herd(size: int = 40, seed: int = 42) -> list[SimCow]:
    """Deterministic herd. size and seed must match modules/db seed (40, 42) for a demo."""
    return [_from_sample(c, i, seed) for i, c in enumerate(sample_herd(size, seed=seed))]
