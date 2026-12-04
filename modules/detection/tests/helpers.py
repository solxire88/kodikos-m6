"""Synthetic herds for tests: 40 cows with daily rhythms, noise and injectable episodes.

Everything is built as window rows (what the features SQL would produce), so the maths,
rules and lifecycle are tested without a database. Simulated data only.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from barn_detection.config import MODULE_ROOT, Settings, load_rules
from barn_detection.engine import Engine
from barn_detection.repository import CowInfo, MemoryRepository
from barn_detection.signals import WindowRow

RULES = load_rules(MODULE_ROOT / "rules" / "rules.v0.yaml")
TZ = ZoneInfo("Africa/Algiers")
# local midnight of the first day; as_of defaults to 16 days later at 12:00 local
DAY0 = datetime(2026, 11, 18, tzinfo=TZ).astimezone(UTC)
NOW = DAY0 + timedelta(days=16, hours=12)
COWS = [str(4100 + i) for i in range(40)]

# expected value per 3 h window, by bucket (local 00,03,...,21)
BASE = {
    "feeding_min": [8, 30, 50, 35, 45, 25, 40, 12],
    "feed_visits": [1, 3, 5, 3, 4, 3, 4, 1],
    "lying_min": [150, 90, 50, 70, 60, 85, 70, 130],
    "rumination_min": [60, 35, 25, 30, 30, 35, 30, 55],
    "activity_index": [6, 14, 18, 14, 16, 13, 15, 8],
    "body_temp_c": [38.3, 38.4, 38.6, 38.8, 38.8, 38.7, 38.6, 38.4],
}
NOISE = {"feeding_min": 0.12, "feed_visits": 0.15, "lying_min": 0.10, "rumination_min": 0.12,
         "activity_index": 0.07, "body_temp_c": 0.0}  # fmt: skip


def windows(
    cows=COWS, days=17, seed=1, episodes=(), herd_shift=None, drop=(), low_coverage=()
) -> list[WindowRow]:  # fmt: skip
    """Window rows for `days` days from DAY0.

    episodes: (cow, from, to, {signal: factor or ("add", x)}) applied to windows in [from, to).
    herd_shift: {signal: factor} applied to every cow for windows in `herd_shift_range`.
    drop: (cow, from, to) windows with no row at all (missing is not zero).
    low_coverage: (cow, from, to, coverage) windows present but badly covered.
    """
    out = []
    for cow in cows:
        rng = random.Random(f"{seed}:{cow}")
        personal = {s: rng.uniform(0.85, 1.15) for s in BASE}
        for w in range(days * 8):
            start = DAY0 + timedelta(hours=3 * w)
            if any(c == cow and a <= start < b for c, a, b in drop):
                continue
            cov = 1.0
            for c, a, b, cv in low_coverage:
                if c == cow and a <= start < b:
                    cov = cv
            for signal, base in BASE.items():
                v = base[w % 8] * personal[signal]
                if signal == "body_temp_c":
                    v = base[w % 8] + (personal[signal] - 1) * 1.0 + rng.gauss(0, 0.07)
                else:
                    v *= 1 + rng.gauss(0, NOISE[signal])
                for c, a, b, effects in episodes:
                    if c == cow and a <= start < b and signal in effects:
                        e = effects[signal]
                        v = v + e[1] if isinstance(e, tuple) else v * e
                if herd_shift:
                    for (a, b), effects in herd_shift:
                        if a <= start < b and signal in effects:
                            v *= effects[signal]
                out.append(WindowRow(cow, signal, start, max(0.0, v), cov))
    return out


def engine(rows=None, budget=None, **repo_attrs):
    repo = MemoryRepository()
    repo.cow_list = [CowInfo(c, "lactating") for c in COWS]
    repo.windows = rows if rows is not None else windows()
    for k, v in repo_attrs.items():
        setattr(repo, k, v)
    settings = Settings(coverage_min=0.6, daily_budget=budget)
    return Engine(settings, RULES, repo), repo


def alerts_of(repo, type_=None, cow=None):
    return [
        a
        for a in repo.alerts.values()
        if (type_ is None or a["type"] == type_) and (cow is None or a["cow_id"] == cow)
    ]


# canned episodes
HEAT = {"activity_index": 1.9, "feeding_min": 0.65, "lying_min": 0.5}
FEVER = {"feeding_min": 0.5, "rumination_min": 0.5, "activity_index": 0.65,
         "body_temp_c": ("add", 1.4), "lying_min": 1.3}  # fmt: skip
LAME = {"lying_min": 1.55, "feed_visits": 0.6, "activity_index": 0.7, "feeding_min": 0.9}
