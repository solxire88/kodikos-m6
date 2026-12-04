"""Alerts as the API shows them: row to contract, evidence parsing, ranking order.

Detection owns alerts (creates them, scores them, closes them). The API only reads them,
marks them acknowledged and stores staff feedback. Ranking is detection's score; no agent
ever reorders the list.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from barn_contracts.http_models import EvidenceItem, LocalizedMessage, RecordContextItem

log = logging.getLogger(__name__)

ALERT_COLUMNS = (
    "id, site_id, cow_id, type, severity, score, status, title_key, title_params, opened_at,"
    " updated_at, closed_at, rule_version, model_name, model_version, source"
)


def ranking(alias: str = "") -> str:
    """ORDER BY for alerts: most severe first, then detection's score, then oldest."""
    p = f"{alias}." if alias else ""
    return (
        f"CASE {p}severity WHEN 'urgent' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END,"
        f" {p}score DESC, {p}opened_at"
    )


CLOSED_STATUSES = ("resolved", "false_alarm")


def message(key: str, params: dict[str, Any] | None) -> dict[str, Any]:
    return {"key": key, "params": params or None}


def alert_out(row: dict[str, Any]) -> dict[str, Any]:
    model = (
        {"name": row["model_name"], "version": row["model_version"]}
        if row.get("model_name")
        else None
    )
    return {
        "id": row["id"],
        "site_id": row["site_id"],
        "cow_id": row["cow_id"],
        "type": row["type"],
        "severity": row["severity"],
        "score": row["score"],
        "status": row["status"],
        "title": message(row["title_key"], row["title_params"]),
        "opened_at": row["opened_at"],
        "updated_at": row["updated_at"],
        "closed_at": row["closed_at"],
        "rule_version": row["rule_version"],
        "model": model,
        "source": row["source"],
    }


def event_kind(row: dict[str, Any]) -> str:
    """`created`, `updated` or `closed`, for the SSE `AlertEvent`."""
    if row["status"] in CLOSED_STATUSES or row["closed_at"] is not None:
        return "closed"
    if row["updated_at"] == row["opened_at"]:
        return "created"
    return "updated"


def valid_items(model: type, items: Any, alert_id: int, what: str) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        try:
            out.append(model.model_validate(item).model_dump(mode="json", exclude_none=True))
        except ValidationError:
            # Detection wrote something the contract does not allow: skip it, keep the rest.
            log.warning("alert %s: dropped invalid %s item", alert_id, what)
    return out


def split_evidence(raw: Any, alert_id: int) -> dict[str, list[dict[str, Any]]]:
    """`alert.evidence` is `EvidenceItem[]`, or an object with the items plus `reasons`
    and `record_context` (modules/detection/CONTRACTS.md). Invalid entries are dropped."""
    if isinstance(raw, dict):
        items = raw.get("items", raw.get("signals", raw.get("evidence", [])))
        reasons = raw.get("reasons", [])
        context = raw.get("record_context", [])
    else:
        items, reasons, context = raw, [], []
    return {
        "evidence": valid_items(EvidenceItem, items, alert_id, "evidence"),
        "reasons": valid_items(LocalizedMessage, reasons, alert_id, "reason"),
        "record_context": valid_items(RecordContextItem, context, alert_id, "record context"),
    }
