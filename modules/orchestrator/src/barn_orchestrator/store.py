"""Where the orchestrator's state lives in Postgres.

Proposals: rows of `agent_proposal`, written by Model Ops, decided by a person. The orchestrator
may INSERT a proposal and UPDATE only `status` and `applied_at` (database grants). It never
decides: a row becomes `approved` through the API, and only then is applied. `listen_and_apply`
wakes on `NOTIFY proposal_changed` and, as a safety net, sweeps on a timer (a notification sent
while this service was down is not replayed).

Registry: `model_registry`, `signal_binding` and `model_schedule`, which vision, ingest and
detection read through `cfg_v_model_schedule` and `cfg_v_signal_binding`. The in-memory
`Registry` stays the working copy; `PgRegistryStore.save` writes it after every change and
`load` rebuilds it at start-up.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from barn_orchestrator.registry import ModelRecord, Registry, Schedule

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


class StoreRefused(Exception):
    """The database refused a change for a reason retrying will not fix (a constraint)."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, detail


class RegistryStore(Protocol):
    def load(self) -> Registry:
        """The registry as last saved (empty when nothing was saved)."""

    def save(self, registry: Registry) -> None:
        """Make the stored registry equal to `registry`. Raises StoreRefused on a constraint."""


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


class PgRegistryStore:
    """Registry in `model_registry`, `signal_binding` and `model_schedule` for one site.

    `save` writes the whole state in one transaction, so it is safe to call after any change and
    to repeat. Rows are never deleted: a model keeps its row (state `retired` or `disabled`), a
    replaced binding is closed with `valid_to`, and a schedule is switched off with `enabled`.
    """

    def __init__(self, database_url: str, site_id: str, cpu_budget: float | None = None) -> None:
        self.database_url = database_url
        self.site_id = site_id
        self.cpu_budget = cpu_budget

    def load(self) -> Registry:
        reg = Registry() if self.cpu_budget is None else Registry(cpu_budget=self.cpu_budget)
        with psycopg.connect(
            self.database_url, row_factory=dict_row, autocommit=True, connect_timeout=5
        ) as conn:
            # Oldest retirement first, so a rollback finds the most recent one last.
            models = conn.execute(
                "SELECT id, name, version, manifest, state FROM model_registry"
                " ORDER BY updated_at, id"
            ).fetchall()
            by_id: dict[int, tuple[str, str]] = {}
            for r in models:
                record = ModelRecord(r["manifest"], r["state"])
                reg.models[record.key] = record
                by_id[r["id"]] = record.key
                if r["state"] == "retired":
                    reg._retired_counter += 1
                    record.retired_seq = reg._retired_counter
            for r in conn.execute(
                "SELECT signal, model_id FROM signal_binding"
                " WHERE site_id = %s AND valid_to IS NULL",
                (self.site_id,),
            ):
                reg.bindings[r["signal"]] = by_id[r["model_id"]]
            for r in conn.execute(
                "SELECT cam_id, zone_name, model_id, fps, mode, enabled FROM model_schedule"
                " WHERE site_id = %s ORDER BY id",
                (self.site_id,),
            ):
                reg.schedules.append(
                    Schedule(
                        by_id[r["model_id"]],
                        r["cam_id"],
                        r["zone_name"],
                        float(r["fps"]),
                        r["mode"],
                        r["enabled"],
                    )
                )
        return reg

    def save(self, registry: Registry) -> None:
        try:
            with psycopg.connect(
                self.database_url, row_factory=dict_row, connect_timeout=5
            ) as conn:  # leaving the block commits, an exception rolls back
                ids = self._save_models(conn, registry)
                self._save_bindings(conn, registry, ids)
                self._save_schedules(conn, registry, ids)
        except psycopg.errors.IntegrityError as err:
            raise StoreRefused("registry.refused", str(err).splitlines()[0]) from err

    @staticmethod
    def _save_models(conn: psycopg.Connection[dict[str, Any]], reg: Registry) -> dict[Key, int]:
        ids: dict[Key, int] = {}
        for key, record in reg.models.items():
            # The manifest is immutable once registered: only the state can change.
            conn.execute(
                "INSERT INTO model_registry (name, version, manifest, state)"
                " VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (name, version) DO UPDATE SET state = EXCLUDED.state,"
                " updated_at = now() WHERE model_registry.state <> EXCLUDED.state",
                (key[0], key[1], Jsonb(record.manifest), record.state),
            )
            row = conn.execute(
                "SELECT id FROM model_registry WHERE name = %s AND version = %s", key
            ).fetchone()
            ids[key] = int(row["id"])
        return ids

    def _save_bindings(
        self, conn: psycopg.Connection[dict[str, Any]], reg: Registry, ids: dict[Key, int]
    ) -> None:
        active = {
            r["signal"]: r
            for r in conn.execute(
                "SELECT id, signal, model_id FROM signal_binding"
                " WHERE site_id = %s AND valid_to IS NULL",
                (self.site_id,),
            )
        }
        for signal, row in active.items():
            key = reg.bindings.get(signal)
            if key is None or ids[key] != row["model_id"]:
                conn.execute(
                    "UPDATE signal_binding SET valid_to = now() WHERE id = %s", (row["id"],)
                )
        for signal, key in reg.bindings.items():
            row = active.get(signal)
            if row is None or ids[key] != row["model_id"]:
                conn.execute(
                    "INSERT INTO signal_binding (site_id, signal, model_id) VALUES (%s, %s, %s)",
                    (self.site_id, signal, ids[key]),
                )

    def _save_schedules(
        self, conn: psycopg.Connection[dict[str, Any]], reg: Registry, ids: dict[Key, int]
    ) -> None:
        stored: dict[tuple[str, str | None, int, str], list[dict[str, Any]]] = {}
        for r in conn.execute(
            "SELECT id, cam_id, zone_name, model_id, fps, mode, enabled FROM model_schedule"
            " WHERE site_id = %s ORDER BY id",
            (self.site_id,),
        ):
            stored.setdefault((r["cam_id"], r["zone_name"], r["model_id"], r["mode"]), []).append(r)
        for sched in reg.schedules:
            model_id = ids[sched.key]
            rows = stored.get((sched.cam_id, sched.zone, model_id, sched.mode))
            if rows:
                row = rows.pop(0)
                if float(row["fps"]) != sched.fps or row["enabled"] != sched.enabled:
                    conn.execute(
                        "UPDATE model_schedule SET fps = %s, enabled = %s WHERE id = %s",
                        (sched.fps, sched.enabled, row["id"]),
                    )
            else:
                conn.execute(
                    "INSERT INTO model_schedule"
                    " (site_id, cam_id, zone_name, model_id, fps, mode, enabled)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        self.site_id,
                        sched.cam_id,
                        sched.zone,
                        model_id,
                        sched.fps,
                        sched.mode,
                        sched.enabled,
                    ),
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
