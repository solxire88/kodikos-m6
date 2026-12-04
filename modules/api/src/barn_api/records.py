"""Record events: which table holds which kind, ids, and the derived repro status.

Repro status is derived from records, never predicted (brief §3.4). The day counts
below are common rules of thumb to be reviewed with the farm vet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from barn_api.errors import ApiError

COW_ID_PATTERN = r"^[A-Za-z0-9_-]{1,32}$"  # cow.cow_id CHECK and the CowId path parameter

REPRO_KINDS = frozenset({"heat_observed", "insemination", "pregnancy_check", "calving", "dry_off"})
HEALTH_KINDS = frozenset(
    {"treatment", "diagnosis", "lameness_score", "bcs", "hoof_trim", "vaccination"}
)
STATUS_KIND = "status_change"
EVENT_TABLES = ("repro_event", "health_event", "cow_status_event")

GESTATION_DAYS = 283
PREGNANCY_CHECK_AFTER_DAYS = 35


def table_for_kind(kind: str) -> str:
    if kind in REPRO_KINDS:
        return "repro_event"
    if kind in HEALTH_KINDS:
        return "health_event"
    if kind == STATUS_KIND:
        return "cow_status_event"
    raise ApiError(422, "error.event.unknown_kind", {"kind": kind})


def event_id(table: str, row_id: int) -> str:
    return f"{table}:{row_id}"


def parse_event_id(value: str) -> tuple[str, int]:
    table, _, raw = value.partition(":")
    if table not in EVENT_TABLES or not raw.isdigit():
        raise ApiError(422, "error.event.bad_id", {"event_id": value})
    return table, int(raw)


@dataclass(frozen=True)
class ReproEvent:
    kind: str
    event_date: date
    details: dict[str, Any]


@dataclass(frozen=True)
class ReproSummary:
    parity: int
    days_in_milk: int | None
    repro_status: str | None
    expected_calving_date: date | None


def derive_repro(events: list[ReproEvent], status: str, today: date) -> ReproSummary:
    """Summarise current repro events (corrected events must already be excluded)."""
    calvings = sorted(e.event_date for e in events if e.kind == "calving")
    last_calving = calvings[-1] if calvings else None
    days_in_milk = (
        (today - last_calving).days if status == "lactating" and last_calving is not None else None
    )

    inseminations = sorted(
        e.event_date
        for e in events
        if e.kind == "insemination" and (last_calving is None or e.event_date > last_calving)
    )
    last_ins = inseminations[-1] if inseminations else None

    repro_status: str | None
    expected: date | None = None
    if status in ("sold", "deceased"):
        repro_status = None
    elif last_ins is None:
        repro_status = "open"
    else:
        checks = sorted(
            (e for e in events if e.kind == "pregnancy_check" and e.event_date >= last_ins),
            key=lambda e: e.event_date,
        )
        result = str(checks[-1].details.get("result", "")).lower() if checks else ""
        if result == "positive":
            repro_status = "pregnant"
            expected = last_ins + timedelta(days=GESTATION_DAYS)
        elif result == "negative":
            repro_status = "open"
        elif (today - last_ins).days >= PREGNANCY_CHECK_AFTER_DAYS:
            repro_status = "due_for_check"
        else:
            repro_status = "inseminated"

    return ReproSummary(len(calvings), days_in_milk, repro_status, expected)
