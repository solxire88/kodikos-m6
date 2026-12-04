"""Record gating (brief 3.4): heat only when the records allow it; calving from expected date.

Pure functions over a cow's reproduction events. Notes and documents are never read here
(they are untrusted text); only the structured events and the cow's status.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any


@dataclass(frozen=True)
class ReproEvent:
    id: int
    kind: str  # heat_observed | insemination | pregnancy_check | calving | dry_off
    event_date: date
    details: dict[str, Any] = field(default_factory=dict)
    corrects: int | None = None


@dataclass
class Gate:
    allowed: bool
    cap: str | None = None  # maximum severity when records are missing
    context: list[dict[str, Any]] = field(default_factory=list)  # RecordContextItem[]
    block: str | None = None  # why not, as a message key (logged, counted)


def effective(events: list[ReproEvent]) -> list[ReproEvent]:
    """Drop events that a later correction replaced."""
    replaced = {e.corrects for e in events if e.corrects is not None}
    return sorted((e for e in events if e.id not in replaced), key=lambda e: e.event_date)


def _ctx(key: str, params: dict[str, Any], event: ReproEvent | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"label": {"key": key, "params": params}}
    if event is not None:
        item["ref"] = {"type": "event", "id": f"repro_event:{event.id}"}
    return item


def last(events: list[ReproEvent], *kinds: str) -> ReproEvent | None:
    for e in reversed(events):
        if e.kind in kinds:
            return e
    return None


def is_pregnant(events: list[ReproEvent]) -> bool:
    """A positive check after the last insemination and no calving since."""
    insem = last(events, "insemination")
    if insem is None:
        return False
    calved = last(events, "calving")
    if calved is not None and calved.event_date >= insem.event_date:
        return False
    return any(
        e.kind == "pregnancy_check"
        and e.event_date >= insem.event_date
        and str(e.details.get("result", "")).lower() == "positive"
        for e in events
    )


def heat_gate(events: list[ReproEvent], status: str, today: date, cfg: dict[str, Any]) -> Gate:
    if status not in ("lactating", "heifer"):
        return Gate(False, block="record.status")
    ev = effective(events)
    if not ev:
        return Gate(True, cap="watch", context=[_ctx("record.repro.missing", {})])
    context: list[dict[str, Any]] = []
    calved = last(ev, "calving")
    if calved is not None:
        since = (today - calved.event_date).days
        if since < int(cfg["vwp_days"]):
            return Gate(False, block="record.vwp")
        context.append(_ctx("record.days_since_calving", {"days": since}, calved))
    if is_pregnant(ev):
        return Gate(False, block="record.pregnant")
    ref = last(ev, "heat_observed", "insemination")
    if ref is None:
        context.append(_ctx("record.heat.first_service", {}))
        return Gate(True, context=context)
    days = (today - ref.event_date).days
    cycle, tol = int(cfg["cycle_days"]), int(cfg["cycle_tolerance_days"])
    if not any(abs(days - cycle * k) <= tol for k in range(1, int(cfg["max_cycles"]) + 1)):
        return Gate(False, block="record.cycle")
    context.append(_ctx("record.days_since_heat", {"days": days}, ref))
    return Gate(True, context=context)


def expected_calving(
    events: list[ReproEvent], gestation_days: int
) -> tuple[date, ReproEvent] | None:
    ev = effective(events)
    if not is_pregnant(ev):
        return None
    insem = last(ev, "insemination")
    assert insem is not None
    return insem.event_date + timedelta(days=gestation_days), insem


def calving_gate(
    events: list[ReproEvent], today: date, cfg: dict[str, Any]
) -> Gate:  # fmt: skip
    got = expected_calving(events, int(cfg["gestation_days"]))
    if got is None:
        return Gate(False, block="record.not_pregnant")
    due, insem = got
    days_to = (due - today).days
    before, after = int(cfg["window_days"]["before"]), int(cfg["window_days"]["after"])
    if not -after <= days_to <= before:
        return Gate(False, block="record.outside_window")
    return Gate(True, context=[_ctx("record.calving.expected", {"days": days_to}, insem)])
