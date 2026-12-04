"""proposals: the approval queue. Agents propose, a person approves, a service applies.

The API stores the decision. An approved `model_action` is applied by the orchestrator,
which listens for `proposal_changed`. An approved `record_draft` is applied here, in the
same request, as a normal record event marked `agent_confirmed`; if that fails the proposal
is marked `failed` and nothing is written to the record.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

import psycopg
from fastapi import APIRouter
from pydantic import ValidationError

from barn_api.alerts import message
from barn_api.auth import Conn, User
from barn_api.db import audit
from barn_api.errors import ApiError
from barn_api.routes.cows import insert_event
from barn_contracts.http_models import (
    Proposal,
    ProposalDecision,
    ProposalStatus,
    SourceRef,
)

router = APIRouter(tags=["proposals"])
log = logging.getLogger(__name__)

LIST_LIMIT = 200
COLUMNS = (
    "id, site_id, kind, created_by_agent, run_id, payload, evidence, summary_key, summary_params,"
    " status, decided_by, decided_at, applied_at, created_at"
)


def proposal_out(row: dict[str, Any]) -> dict[str, Any]:
    evidence = []
    for item in row["evidence"] if isinstance(row["evidence"], list) else []:
        try:
            evidence.append(
                SourceRef.model_validate(item).model_dump(mode="json", exclude_none=True)
            )
        except ValidationError:
            log.warning("proposal %s: dropped invalid evidence item", row["id"])
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "created_at": row["created_at"],
        "created_by_agent": row["created_by_agent"],
        "run_id": str(row["run_id"]) if row["run_id"] else None,
        "summary": message(row["summary_key"], row["summary_params"]),
        "payload": row["payload"],
        "evidence": evidence,
        "decided_by": row["decided_by"],
        "decided_at": row["decided_at"],
        "applied_at": row["applied_at"],
    }


@router.get("/proposals", operation_id="listProposals", response_model=list[Proposal])
def list_proposals(
    user: User, conn: Conn, status: ProposalStatus | None = None
) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM agent_proposal WHERE site_id = %s"
        " AND (%s::text IS NULL OR status = %s)"
        " ORDER BY created_at DESC, id DESC LIMIT %s",
        (
            user.site_id,
            status.value if status else None,
            status.value if status else None,
            LIST_LIMIT,
        ),
    ).fetchall()
    return [proposal_out(r) for r in rows]


def _get(conn: psycopg.Connection[Any], site_id: str, proposal_id: int) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {COLUMNS} FROM agent_proposal WHERE id = %s AND site_id = %s",
        (proposal_id, site_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "error.proposal.not_found", {"proposal_id": proposal_id})
    return row


@router.get("/proposals/{proposal_id}", operation_id="getProposal", response_model=Proposal)
def get_proposal(proposal_id: int, user: User, conn: Conn) -> dict[str, Any]:
    return proposal_out(_get(conn, user.site_id, proposal_id))


def _apply_draft(conn: psycopg.Connection[Any], row: dict[str, Any], user_id: int) -> str:
    """Write the drafted event to the record. Returns the new event id."""
    payload = row["payload"]
    try:
        event_date = (
            date.fromisoformat(payload["event_date"]) if payload.get("event_date") else None
        )
        cow_id, kind = payload["cow_id"], payload["event_type"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiError(422, "error.proposal.bad_payload") from exc
    created = insert_event(
        conn,
        site_id=row["site_id"],
        cow_id=cow_id,
        author_id=user_id,
        kind=kind,
        event_date=event_date or datetime.now(UTC).date(),
        details=payload.get("fields") or {},
        entry_source="agent_confirmed",
    )
    return created["event_id"]


def _decide(
    proposal_id: int, body: ProposalDecision | None, user: User, conn: Conn, approve: bool
) -> dict[str, Any]:
    if user.role != "admin":
        raise ApiError(403, "error.proposal.forbidden")
    status = "approved" if approve else "rejected"
    row = conn.execute(
        "UPDATE agent_proposal SET status = %s, decided_by = %s, decided_at = now(),"
        " decision_comment = %s WHERE id = %s AND site_id = %s AND status = 'proposed'"
        f" RETURNING {COLUMNS}",
        (status, user.id, body.comment if body else None, proposal_id, user.site_id),
    ).fetchone()
    if row is None:
        current = _get(conn, user.site_id, proposal_id)  # 404 when it does not exist
        raise ApiError(409, "error.proposal.not_pending", {"status": current["status"]})

    details: dict[str, Any] = {"kind": row["kind"], "decision": status}
    if approve and row["kind"] == "record_draft":
        try:
            with conn.transaction():  # a failed apply leaves no half-written event
                details["event_id"] = _apply_draft(conn, row, user.id)
            applied_status = "applied"
        except ApiError as exc:
            details["apply_error"] = exc.key
            applied_status = "failed"
        row = conn.execute(
            "UPDATE agent_proposal SET status = %s,"
            " applied_at = CASE WHEN %s = 'applied' THEN now() END"
            f" WHERE id = %s RETURNING {COLUMNS}",
            (applied_status, applied_status, proposal_id),
        ).fetchone()
        details["decision"] = applied_status

    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action=f"proposal.{'approve' if approve else 'reject'}",
        entity_type="proposal",
        entity_id=proposal_id,
        details=details,
    )
    conn.commit()
    return proposal_out(row)


@router.post(
    "/proposals/{proposal_id}/approve", operation_id="approveProposal", response_model=Proposal
)
def approve_proposal(
    proposal_id: int, user: User, conn: Conn, body: ProposalDecision | None = None
) -> dict[str, Any]:
    return _decide(proposal_id, body, user, conn, approve=True)


@router.post(
    "/proposals/{proposal_id}/reject", operation_id="rejectProposal", response_model=Proposal
)
def reject_proposal(
    proposal_id: int, user: User, conn: Conn, body: ProposalDecision | None = None
) -> dict[str, Any]:
    return _decide(proposal_id, body, user, conn, approve=False)
