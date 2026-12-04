"""Deterministic sample herd for tests. Simulated data only (source='sim')."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

BREEDS = ("Holstein", "Montbeliarde", "Fleckvieh", "crossbred")
NAMES_EN = ("Daisy", "Bella", "Luna", "Rosie", "Molly", "Stella", "Ruby", "Hazel")
NAMES_AR = ("زهرة", "نجمة", "قمر", "وردة", "غزالة", "ياسمين", "سلمى", "ريم")


@dataclass(frozen=True)
class SampleCow:
    cow_id: str
    farm_number: str
    name: str
    breed: str
    birth_date: date
    status: str
    uhf_tag: str
    repro_events: list[dict] = field(default_factory=list)


def sample_herd(n: int = 40, seed: int = 42, today: date | None = None) -> list[SampleCow]:
    rng = random.Random(seed)
    today = today or date(2026, 12, 4)
    herd: list[SampleCow] = []
    for i in range(n):
        number = str(4100 + i)
        names = NAMES_AR if i % 2 else NAMES_EN
        last_calving = today - timedelta(days=rng.randint(20, 300))
        events = [{"kind": "calving", "event_date": last_calving.isoformat()}]
        if rng.random() < 0.6:
            ins = last_calving + timedelta(days=rng.randint(50, 90))
            if ins < today:
                events.append({"kind": "insemination", "event_date": ins.isoformat()})
        herd.append(
            SampleCow(
                cow_id=number,
                farm_number=number,
                name=names[i % len(names)],
                breed=rng.choice(BREEDS),
                birth_date=today - timedelta(days=rng.randint(2 * 365, 8 * 365)),
                status="lactating" if rng.random() < 0.85 else "dry",
                uhf_tag=f"E28011606000{i:012X}",
                repro_events=events,
            )
        )
    return herd
