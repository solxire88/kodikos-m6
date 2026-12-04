"""Model registry: manifests, the state machine, signal bindings and the camera schedule.

Everything here is deterministic and applies only what it is told. State changes come from
approved proposals or from the watchdog, never from an agent. Each change is appended to the
audit list. Models are keyed by (name, version).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from barn_contracts import errors

Key = tuple[str, str]

STATES = ("registered", "shadow", "canary", "live", "disabled", "retired")
TRANSITIONS: dict[str, frozenset[str]] = {
    "registered": frozenset({"shadow", "disabled", "retired"}),
    "shadow": frozenset({"canary", "live", "disabled", "retired"}),
    "canary": frozenset({"shadow", "live", "disabled", "retired"}),
    "live": frozenset({"disabled", "retired"}),
    "disabled": frozenset({"shadow", "retired"}),
    "retired": frozenset({"live"}),  # only used by a rollback
}
ACTIONS = ("promote", "rollback", "disable", "enable_shadow", "schedule")
DEFAULT_CPU_MS = 50.0  # when a manifest gives no measured cost


class RegistryError(Exception):
    """A refused change. `key` is a message key, never English text."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, detail


@dataclass
class ModelRecord:
    manifest: dict[str, Any]
    state: str = "registered"
    retired_seq: int = 0  # order of retirement, for rollback

    @property
    def key(self) -> Key:
        return (self.manifest["name"], self.manifest["version"])

    @property
    def capabilities(self) -> list[str]:
        return list(self.manifest["capabilities"])


@dataclass
class Schedule:
    key: Key
    cam_id: str
    zone: str | None
    fps: float
    mode: str  # live | shadow
    enabled: bool = True


@dataclass
class Registry:
    cpu_budget: float = 2.0  # CPU cores' worth of model time per second
    models: dict[Key, ModelRecord] = field(default_factory=dict)
    bindings: dict[str, Key] = field(default_factory=dict)  # signal -> authoritative model
    schedules: list[Schedule] = field(default_factory=list)
    audit: list[dict[str, Any]] = field(default_factory=list)
    _retired_counter: int = 0

    def log(self, actor: str, action: str, entity: str, **details: Any) -> None:
        self.audit.append(
            {
                "ts": datetime.now(UTC).isoformat(),
                "actor": actor,
                "action": action,
                "entity_type": "model",
                "entity_id": entity,
                "details": details,
            }
        )

    # ---------------------------------------------------------------- registration

    def register(self, manifest: dict[str, Any], actor: str = "system") -> ModelRecord:
        """Add a model only if its manifest validates against the contract."""
        problems = errors("model-manifest", manifest)
        if problems:
            raise RegistryError("manifest.invalid", problems[0])
        key = (manifest["name"], manifest["version"])
        if key in self.models:
            raise RegistryError("model.exists", f"{key[0]}:{key[1]}")
        record = self.models[key] = ModelRecord(copy.deepcopy(manifest))
        self.log(actor, "model.register", _id(key))
        return record

    def get(self, key: Key) -> ModelRecord:
        record = self.models.get(key)
        if record is None:
            raise RegistryError("model.unknown", _id(key))
        return record

    # ---------------------------------------------------------------- states

    def transition(self, key: Key, state: str, actor: str, reason: str = "") -> None:
        record = self.get(key)
        if state not in TRANSITIONS[record.state]:
            raise RegistryError("model.bad_transition", f"{record.state} -> {state}")
        old, record.state = record.state, state
        if state == "retired":
            self._retired_counter += 1
            record.retired_seq = self._retired_counter
        if state in ("disabled", "retired"):
            self._drop_bindings(key)
            self._disable_schedules(key)
        self.log(actor, "model.state", _id(key), from_state=old, to_state=state, reason=reason)

    def _drop_bindings(self, key: Key) -> None:
        for signal in [s for s, k in self.bindings.items() if k == key]:
            del self.bindings[signal]

    def _disable_schedules(self, key: Key) -> None:
        for s in self.schedules:
            if s.key == key:
                s.enabled = False

    # ---------------------------------------------------------------- bindings

    def bind(self, signal: str, key: Key, actor: str) -> None:
        """Make `key` the one authoritative model for `signal` (replacing any other)."""
        record = self.get(key)
        if signal not in record.capabilities:
            raise RegistryError("binding.not_a_capability", f"{signal} not in {_id(key)}")
        if record.state != "live":
            raise RegistryError("binding.not_live", _id(key))
        previous = self.bindings.get(signal)
        self.bindings[signal] = key
        self.log(
            actor,
            "signal.bind",
            _id(key),
            signal=signal,
            replaced=_id(previous) if previous else None,
        )

    def authoritative(self, signal: str) -> Key | None:
        return self.bindings.get(signal)

    def bound_signals(self, key: Key) -> list[str]:
        return sorted(s for s, k in self.bindings.items() if k == key)

    # ---------------------------------------------------------------- schedule

    def cpu_load(self, extra: float = 0.0) -> float:
        """Model time per second of all enabled schedules, in CPU cores."""
        total = sum(
            s.fps * self.get(s.key).manifest.get("cost", {}).get("cpu_ms_per_frame", DEFAULT_CPU_MS)
            for s in self.schedules
            if s.enabled
        )
        return total / 1000 + extra

    def add_schedule(
        self, key: Key, cam_id: str, zone: str | None, fps: float, actor: str
    ) -> Schedule:
        record = self.get(key)
        if record.state not in ("shadow", "canary", "live"):
            raise RegistryError("schedule.model_not_runnable", record.state)
        max_fps = record.manifest["fps"]["max"]
        if fps > max_fps:
            raise RegistryError("schedule.fps_above_model_max", f"{fps} > {max_fps}")
        cost = record.manifest.get("cost", {}).get("cpu_ms_per_frame", DEFAULT_CPU_MS)
        if self.cpu_load(fps * cost / 1000) > self.cpu_budget:
            raise RegistryError("schedule.over_budget", f"{self.cpu_load(fps * cost / 1000):.2f}")
        mode = "live" if record.state == "live" else "shadow"
        sched = Schedule(key, cam_id, zone, fps, mode)
        self.schedules.append(sched)
        self.log(actor, "schedule.add", _id(key), cam_id=cam_id, zone=zone, fps=fps, mode=mode)
        return sched

    # ---------------------------------------------------------------- proposal actions

    def apply(self, action: str, key: Key, params: dict[str, Any], actor: str) -> None:
        """Carry out one model action. Raises RegistryError and changes nothing it refuses."""
        record = self.get(key)
        if action == "promote":
            self._promote(record, params.get("signal"), actor)
        elif action == "rollback":
            self._rollback(record, actor)
        elif action == "disable":
            self.transition(key, "disabled", actor, "proposal")
        elif action == "enable_shadow":
            self.transition(key, "shadow", actor, "proposal")
        elif action == "schedule":
            sched = params.get("schedule")
            if not sched or "cam_id" not in sched or "fps" not in sched:
                raise RegistryError("schedule.missing", "needs cam_id and fps")
            self.add_schedule(key, sched["cam_id"], sched.get("zone"), sched["fps"], actor)
        else:
            raise RegistryError("action.unknown", action)

    def check(self, action: str, key: Key, params: dict[str, Any]) -> None:
        """Would this action succeed now? Tried on a copy, so nothing here changes."""
        copy.deepcopy(self).apply(action, key, params, "check")

    def _live_siblings(self, record: ModelRecord) -> list[ModelRecord]:
        return [
            m
            for m in self.models.values()
            if m.manifest["name"] == record.manifest["name"]
            and m.state == "live"
            and m is not record
        ]

    def _promote(self, record: ModelRecord, signal: str | None, actor: str) -> None:
        if "live" not in TRANSITIONS[record.state]:
            raise RegistryError("model.bad_transition", f"{record.state} -> live")
        signals = [signal] if signal else record.capabilities
        if signal and signal not in record.capabilities:
            raise RegistryError("binding.not_a_capability", f"{signal} not in {_id(record.key)}")
        for old in self._live_siblings(record):
            self.transition(old.key, "retired", actor, f"replaced by {record.manifest['version']}")
        self.transition(record.key, "live", actor, "promote")
        for s in signals:
            self.bind(s, record.key, actor)

    def _rollback(self, record: ModelRecord, actor: str) -> None:
        if record.state != "live":
            raise RegistryError("rollback.not_live", record.state)
        retired = [
            m
            for m in self.models.values()
            if m.manifest["name"] == record.manifest["name"] and m.state == "retired"
        ]
        if not retired:
            raise RegistryError("rollback.no_previous", _id(record.key))
        previous = max(retired, key=lambda m: m.retired_seq)
        self.transition(record.key, "disabled", actor, "rollback")
        self.transition(previous.key, "live", actor, "rollback")
        for s in previous.capabilities:
            self.bind(s, previous.key, actor)


def _id(key: Key | None) -> str:
    return f"{key[0]}:{key[1]}" if key else ""
