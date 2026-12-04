"""The orchestrator saves its registry after every change. Uses a fake store (no database).

The real SQL, grants and restart behaviour are in `test_db_store.py`.
"""

import copy
from dataclasses import dataclass, field

import pytest

from barn_orchestrator.demo import build
from barn_orchestrator.registry import Registry
from barn_orchestrator.service import model_ref
from barn_orchestrator.store import StoreRefused
from tests.test_store import BASE, CAND, FakeStore, promote


@dataclass
class FakeRegistryStore:
    saved: Registry | None = None
    saves: int = 0
    down: bool = False
    refuse: str | None = None
    history: list[dict] = field(default_factory=list)

    def load(self):
        return copy.deepcopy(self.saved) if self.saved else Registry()

    def save(self, registry):
        if self.down:
            raise ConnectionError("database down")
        if self.refuse:
            raise StoreRefused(self.refuse)
        self.saves += 1
        self.saved = copy.deepcopy(registry)
        self.history.append({k: r.state for k, r in registry.models.items()})


def wired():
    orch, store, reg = build(frames=5), FakeStore(), FakeRegistryStore()
    orch.store, orch.registry_store = store, reg
    return orch, store, reg


def test_an_approved_promotion_is_saved_with_its_bindings():
    orch, store, reg = wired()
    promote(orch)
    assert reg.saves == 0  # a proposal changes no model
    store.approve(100)
    orch.apply_approved()
    assert reg.saved.models[CAND].state == "live"
    assert reg.saved.models[BASE].state == "retired"
    assert set(reg.saved.bindings.values()) == {CAND}


def test_the_watchdog_disables_in_memory_even_when_the_database_is_down():
    orch, _, reg = wired()
    reg.down = True
    for _ in range(3):
        orch.record_model_error(model_ref(BASE))
    assert orch.registry.models[BASE].state == "disabled"  # a bad model never keeps running
    assert reg.saved is None
    reg.down = False
    orch.persist()  # the next save writes the whole state, so nothing is lost
    assert reg.saved.models[BASE].state == "disabled"


def test_a_database_outage_leaves_the_proposal_approved_and_the_registry_unchanged():
    orch, store, reg = wired()
    promote(orch)
    store.approve(100)
    reg.down = True
    assert orch.apply_approved() == []
    assert (
        orch.registry.models[CAND].state == "shadow" and orch.registry.models[BASE].state == "live"
    )
    assert store.rows[100]["status"] == "approved"
    reg.down = False
    (done,) = orch.apply_approved()  # the next sweep applies it, once
    assert done.status == "applied" and store.rows[100]["status"] == "applied"
    assert [a["action"] for a in orch.registry.audit].count("proposal.applied") == 1


def test_a_change_the_database_refuses_is_undone_and_reported_as_failed():
    orch, store, reg = wired()
    promote(orch)
    store.approve(100)
    reg.refuse = "registry.refused"
    (done,) = orch.apply_approved()
    assert (done.status, done.error) == ("failed", "registry.refused")
    assert orch.registry.models[CAND].state == "shadow"  # not half applied
    assert orch.registry.authoritative("posture") == BASE
    assert store.rows[100]["status"] == "failed"


def test_register_model_saves_and_refuses_a_bad_manifest():
    orch, reg = build(frames=0), FakeRegistryStore()
    orch.registry_store = reg
    from barn_orchestrator.demo import load_manifest

    new = {**load_manifest("1.1.0"), "version": "1.2.0"}
    orch.register_model(new, state="shadow")
    assert reg.saved.models[("cow-behaviour", "1.2.0")].state == "shadow"
    with pytest.raises(Exception, match=r"manifest\.invalid"):
        orch.register_model({**new, "version": "1.3.0", "capabilities": []})
    assert ("cow-behaviour", "1.3.0") not in reg.saved.models


def test_without_a_registry_store_nothing_changes():
    orch = build(frames=5)
    assert orch.persist() is True
