"""Where proposals live: rows of `agent_proposal`, written by Model Ops, decided by a person.

The orchestrator may INSERT a proposal and UPDATE only `status` and `applied_at` (database
grants). It never decides: a row becomes `approved` through the API, and only then is applied.
`listen_and_apply` wakes on `NOTIFY proposal_changed` and, as a safety net, sweeps on a timer
(a notification sent while this service was down is not replayed).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

if TYPE_CHECKING:
    from barn_orchestrator.service import Orchestrator

log = logging.getLogger(__name__)

Key = tuple[str, str]
SWEEP_SECONDS = 30.0
RECONNECT_SECONDS = (1.0, 2.0, 5.0, 10.0, 30.0)


@dataclass(frozen=True)
class StoredProposal:
    id: int
    action: str
    model: Key
    params: dict[str, Any]
    evidence: list[dict[str, Any]]
    rationale: dict[str, Any] | None
    created_by: str
    decided_by: str | None


class ProposalStore(Protocol):
    def create(self, params: dict[str, Any], agent: str) -> int:
        """Insert a `proposed` model action and return its id."""

    def approved(self) -> list[StoredProposal]:
        """Model actions a person approved and nobody has applied yet."""

    def mark(self, proposal_id: int, status: str) -> None:
        """Record `applied` or `failed` for an approved proposal."""


class PgProposalStore:
    """Postgres implementation. One short connection per call: calls are rare."""

    def __init__(self, database_url: str, site_id: str) -> None:
        self.database_url = database_url
        self.site_id = site_id

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(
            self.database_url, row_factory=dict_row, autocommit=True, connect_timeout=5
        )

    def create(self, params: dict[str, Any], agent: str) -> int:
        model = params["model"]
        with self._connect() as conn:
            row = conn.execute(
                "INSERT INTO agent_proposal (site_id, kind, created_by_agent, payload, evidence,"
                " summary_key, summary_params) VALUES (%s, 'model_action', %s, %s, %s, %s, %s)"
                " RETURNING id",
                (
                    self.site_id,
                    agent,
                    Jsonb(params),
                    Jsonb(params["evidence"]),
                    "proposal.model_action.summary",
                    Jsonb(
                        {
                            "action": params["action"],
                            "model": model["name"],
                            "version": model["version"],
                        }
                    ),
                ),
            ).fetchone()
        return int(row["id"])

    def approved(self) -> list[StoredProposal]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, payload, created_by_agent, decided_by FROM agent_proposal"
                " WHERE site_id = %s AND kind = 'model_action' AND status = 'approved'"
                " ORDER BY id",
                (self.site_id,),
            ).fetchall()
        return [
            StoredProposal(
                id=r["id"],
                action=r["payload"]["action"],
                model=(r["payload"]["model"]["name"], r["payload"]["model"]["version"]),
                params={k: r["payload"][k] for k in ("signal", "schedule") if k in r["payload"]},
                evidence=r["payload"].get("evidence", []),
                rationale=r["payload"].get("rationale"),
                created_by=r["created_by_agent"],
                decided_by=None if r["decided_by"] is None else str(r["decided_by"]),
            )
            for r in rows
        ]

    def mark(self, proposal_id: int, status: str) -> None:
        if status not in ("applied", "failed"):
            raise ValueError(status)
        with self._connect() as conn:
            conn.execute(
                "UPDATE agent_proposal SET status = %s,"
                " applied_at = CASE WHEN %s = 'applied' THEN now() END"
                " WHERE id = %s AND site_id = %s AND status = 'approved'",
                (status, status, proposal_id, self.site_id),
            )


def listen_and_apply(
    database_url: str,
    orch: Orchestrator,
    stop: threading.Event,
    sweep_seconds: float = SWEEP_SECONDS,
) -> None:
    """Apply approved proposals now, on every `proposal_changed`, and every `sweep_seconds`."""
    failures = 0
    while not stop.is_set():
        try:
            with psycopg.connect(database_url, autocommit=True, connect_timeout=5) as conn:
                conn.execute("LISTEN proposal_changed")
                failures = 0
                while not stop.is_set():
                    with orch.lock:
                        orch.apply_approved()
                    # Wait for a notification, or for the next sweep.
                    for _ in conn.notifies(timeout=sweep_seconds, stop_after=1):
                        pass
        except psycopg.Error:
            delay = RECONNECT_SECONDS[min(failures, len(RECONNECT_SECONDS) - 1)]
            failures += 1
            log.exception("proposal listener lost the database; retrying in %.0f s", delay)
            stop.wait(delay)
