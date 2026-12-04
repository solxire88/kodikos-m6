"""The orchestrator: registry + stored observations + watchdog + proposals, as the five tools.

The registry is the working copy, saved to Postgres through `registry_store` after every change
(models, bindings, schedules). Observations and the audit list are still in memory.
Observations enter through `record_observation`; the tool methods return exactly what
`tools.schema.json` defines for the `orchestrator` provider.
Proposals follow: proposed -> approved|rejected (a person) -> applied|failed (this service).
Only approved proposals are applied.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_contracts import errors
from barn_orchestrator import comparison, health
from barn_orchestrator.registry import ACTIONS, Key, ModelRecord, Registry, RegistryError, _id
from barn_orchestrator.store import ProposalStore, RegistryStore, StoreRefused

log = logging.getLogger(__name__)

WATCHDOG_ACTOR = "system"


def key_of(ref: dict[str, str]) -> Key:
    return (ref["name"], ref["version"])


def model_ref(key: Key) -> dict[str, str]:
    return {"name": key[0], "version": key[1]}


def model_source(key: Key) -> dict[str, str]:
    return {"type": "model", "id": _id(key)}


@dataclass
class Proposal:
    id: int
    action: str
    model: Key
    params: dict[str, Any]
    evidence: list[dict[str, Any]]
    rationale: dict[str, Any] | None
    created_by: str
    status: str = "proposed"  # proposed | approved | rejected | applied | failed
    decided_by: str | None = None
    comment: str | None = None
    error: str | None = None


@dataclass
class Orchestrator:
    registry: Registry = field(default_factory=Registry)
    watchdog: health.Watchdog = field(default_factory=health.Watchdog)
    observations: dict[Key, list[dict[str, Any]]] = field(default_factory=dict)
    comparisons: dict[str, dict[str, Any]] = field(default_factory=dict)
    proposals: dict[int, Proposal] = field(default_factory=dict)
    rfid_present: float | None = None  # cows with an RFID read in the window, when known
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    # Where proposals live. None = in memory only (demo and tests).
    store: ProposalStore | None = None
    # Where the registry is saved after each change. None = in memory only (demo and tests).
    registry_store: RegistryStore | None = None
    # Held by the tool API per call and by the approval listener while it applies.
    lock: threading.RLock = field(default_factory=threading.RLock)

    # ---------------------------------------------------------------- inputs

    def record_observation(self, obs: dict[str, Any]) -> bool:
        """Store one observation. Returns False when it was refused (unknown or off model)."""
        problems = errors("cow.observation.v1", obs)
        if problems:
            raise RegistryError("observation.invalid", problems[0])
        key = key_of(obs["model"])
        record = self.registry.models.get(key)
        if record is None or record.state in ("registered", "disabled", "retired"):
            return False
        reason = self.watchdog.check_output(key, obs, set(record.capabilities))
        if reason:
            self._watchdog_disable(key, reason)
            return False
        self.watchdog.record_ok(key)
        self.observations.setdefault(key, []).append(obs)
        return True

    def record_model_error(self, ref: dict[str, str], when: datetime | None = None) -> None:
        """A model crashed or timed out on a frame (reported by the vision worker)."""
        key = key_of(ref)
        self.registry.get(key)
        reason = self.watchdog.record_error(key, when or datetime.now(UTC))
        if reason:
            self._watchdog_disable(key, reason)

    def _watchdog_disable(self, key: Key, reason: str) -> None:
        record = self.registry.models[key]
        if record.state in ("shadow", "canary", "live"):
            self.registry.transition(key, "disabled", WATCHDOG_ACTOR, reason)
            # Disabled in memory first, so a database outage never keeps a bad model running.
            # The next save writes the full state, so a failed one here is repaired later.
            self.persist()

    def persist(self) -> bool:
        """Save the registry. Returns False (and logs) when the database could not take it."""
        if self.registry_store is None:
            return True
        try:
            self.registry_store.save(self.registry)
        except Exception:
            log.exception("could not save the registry; the next change will retry")
            return False
        return True

    def register_model(self, manifest: dict[str, Any], state: str | None = None) -> ModelRecord:
        """Register a model (validated against its manifest) and save it."""
        record = self.registry.register(manifest)
        if state:
            self.registry.transition(record.key, state, "system")
        self.persist()
        return record

    # ---------------------------------------------------------------- tools

    def list_models(self, _params: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "models": [
                {
                    "model": model_ref(r.key),
                    "state": r.state,
                    "capabilities": r.capabilities,
                    "bound_signals": self.registry.bound_signals(r.key),
                    "source": model_source(r.key),
                }
                for r in self.registry.models.values()
            ]
        }

    def model_health(self, params: dict[str, Any]) -> dict[str, Any]:
        key = key_of(params["model"])
        self.registry.get(key)
        end = self._now()
        start = end - timedelta(hours=params.get("window_h", 24))
        stored = self.observations.get(key, [])
        return {
            "model": model_ref(key),
            "window": {"from": _iso(start), "to": _iso(end)},
            "counters": health.counters(
                stored, self.watchdog.errors.get(key, []), start, end, self.rfid_present
            ),
            "watchdog": "tripped" if key in self.watchdog.tripped else "ok",
            "source": model_source(key),
        }

    def compare_models(self, params: dict[str, Any]) -> dict[str, Any]:
        base_key, cand_key = key_of(params["baseline"]), key_of(params["candidate"])
        base, cand = self.registry.get(base_key), self.registry.get(cand_key)
        start, end = (
            health.parse_ts(params["window"]["from"]),
            health.parse_ts(params["window"]["to"]),
        )
        signals = comparison.common_signals(base.manifest, cand.manifest)
        if params.get("signals"):
            signals = [s for s in signals if s in params["signals"]]
        per_signal = comparison.compare(
            self._in_window(base_key, start, end), self._in_window(cand_key, start, end), signals
        )
        cid = (
            "cmp-"
            + hashlib.sha1(
                json.dumps([_id(base_key), _id(cand_key), params["window"], signals]).encode()
            ).hexdigest()[:12]
        )
        result = {
            "comparison_id": cid,
            "baseline": model_ref(base_key),
            "candidate": model_ref(cand_key),
            "per_signal": per_signal,
            "source": {"type": "comparison", "id": cid},
        }
        self.comparisons[cid] = result
        return result

    def run_replay_check(self, params: dict[str, Any]) -> dict[str, Any]:
        """Check the manifest and that stored output stays within the manifest's declared signals.

        Phase 1 replays stored observations; there are no stored clips to replay yet.
        """
        key = key_of(params["model"])
        record = self.registry.get(key)
        manifest_ok = not errors("model-manifest", record.manifest)
        stored = self.observations.get(key, [])
        by_frame = {(o["cam_id"], o["frame_seq"]): o for o in stored}
        wanted = params.get("clip_ids")
        frames = [by_frame[k] for k in sorted(by_frame)][: params.get("max_clips", 10)]
        if wanted:
            frames = [o for o in frames if f"{o['cam_id']}:{o['frame_seq']}" in wanted]
        failures = []
        caps = set(record.capabilities)
        for o in frames:
            bad = errors("cow.observation.v1", o)
            reason = health._implausible(o, caps)
            if bad or reason:
                failures.append(
                    {
                        "key": "replay.frame_failed",
                        "params": {
                            "frame": f"{o['cam_id']}:{o['frame_seq']}",
                            "reason": reason or "schema",
                        },
                    }
                )
        return {
            "model": model_ref(key),
            "manifest_valid": manifest_ok,
            "contract_valid": not failures,
            "clips_checked": len(frames),
            "failures": failures,
            "source": {"type": "model", "id": f"{_id(key)}:replay"},
        }

    def create_proposal(self, params: dict[str, Any], agent: str = "model_ops") -> dict[str, Any]:
        """Open a proposal. It must be possible to apply now; nothing is applied here."""
        action, key = params["action"], key_of(params["model"])
        if action not in ACTIONS:
            raise RegistryError("action.unknown", action)
        self.registry.check(action, key, params)
        pid = self.store.create(params, agent) if self.store else len(self.proposals) + 1
        self.proposals[pid] = Proposal(
            id=pid,
            action=action,
            model=key,
            params={k: params[k] for k in ("signal", "schedule") if k in params},
            evidence=params["evidence"],
            rationale=params.get("rationale"),
            created_by=agent,
        )
        self.registry.log(
            f"agent:{agent}", "proposal.create", _id(key), proposal_id=pid, model_action=action
        )
        return {"proposal_id": str(pid), "status": "proposed"}

    # ---------------------------------------------------------------- approval and applying

    def decide(
        self, proposal_id: int, approve: bool, user: str, comment: str | None = None
    ) -> Proposal:
        """A person's decision (in production it arrives through the API as a status change)."""
        p = self.proposals[proposal_id]
        if p.status != "proposed":
            raise RegistryError("proposal.already_decided", p.status)
        p.status = "approved" if approve else "rejected"
        p.decided_by, p.comment = user, comment
        self.registry.log(f"user:{user}", f"proposal.{p.status}", _id(p.model), proposal_id=p.id)
        return p

    def apply_approved(self) -> list[Proposal]:
        """Apply every approved proposal, and only those. Returns the ones handled.

        With a store, approvals are read from `agent_proposal` first (a person approved them
        through the API) and the outcome is written back as `applied` or `failed`.
        """
        if self.store:
            self._pull_approved(self.store)
        done = []
        for p in self.proposals.values():
            if p.status != "approved":
                continue
            before = copy.deepcopy(self.registry)
            try:
                self.registry.apply(p.action, p.model, {**p.params}, f"user:{p.decided_by}")
                if self.registry_store:
                    self.registry_store.save(self.registry)
            except (RegistryError, StoreRefused) as err:
                # Nothing a refused change did stays: the registry goes back to what it was.
                if self.registry_store:
                    self.registry = before
                p.status, p.error = "failed", err.key
                self.registry.log(
                    WATCHDOG_ACTOR, "proposal.failed", _id(p.model), proposal_id=p.id, error=err.key
                )
            except Exception:
                # Database down: undo, leave the row `approved`, and try again on the next sweep.
                self.registry = before
                log.exception("could not save proposal %s; it stays approved", p.id)
                continue
            else:
                p.status = "applied"
                if p.action in ("promote", "enable_shadow"):
                    self.watchdog.reset(p.model)
                self.registry.log(
                    WATCHDOG_ACTOR, "proposal.applied", _id(p.model), proposal_id=p.id
                )
            done.append(p)
            if self.store:
                self._push_outcome(self.store, p)
        return done

    def _pull_approved(self, store: ProposalStore) -> None:
        for row in store.approved():
            p = self.proposals.get(row.id)
            if p is None:  # made before a restart, or by another process
                p = self.proposals[row.id] = Proposal(
                    id=row.id,
                    action=row.action,
                    model=row.model,
                    params=row.params,
                    evidence=row.evidence,
                    rationale=row.rationale,
                    created_by=row.created_by,
                )
            if p.status in ("applied", "failed"):
                self._push_outcome(store, p)  # the write-back failed last time: try again
                continue
            p.status, p.decided_by = "approved", row.decided_by

    def _push_outcome(self, store: ProposalStore, p: Proposal) -> None:
        try:
            store.mark(p.id, p.status)
        except Exception:  # database down: the row stays approved and is retried on the next sweep
            log.exception("could not record the outcome of proposal %s", p.id)

    # ---------------------------------------------------------------- helpers

    def _in_window(self, key: Key, start: datetime, end: datetime) -> list[dict[str, Any]]:
        return [
            o for o in self.observations.get(key, []) if start <= health.parse_ts(o["ts"]) <= end
        ]

    def _now(self) -> datetime:
        return self.clock()

    def record(self, key: Key) -> ModelRecord:
        return self.registry.get(key)


def _iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
