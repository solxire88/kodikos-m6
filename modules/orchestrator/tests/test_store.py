"""Proposals through a store (the `agent_proposal` table) and the tool API port.

The store here is a fake with the same behaviour as the Postgres one. The real SQL is in
`test_db_store.py`, which needs TEST_DATABASE_URL.
"""

from dataclasses import dataclass, field

from barn_orchestrator.demo import build
from barn_orchestrator.main import tool_api_port
from barn_orchestrator.service import model_ref
from barn_orchestrator.store import StoredProposal

BASE, CAND = ("cow-behaviour", "1.0.0"), ("cow-behaviour", "1.1.0")


@dataclass
class FakeStore:
    rows: dict[int, dict] = field(default_factory=dict)
    marks: list[tuple[int, str]] = field(default_factory=list)
    broken: bool = False

    def create(self, params, agent):
        pid = 100 + len(self.rows)
        self.rows[pid] = {"params": params, "agent": agent, "status": "proposed", "by": None}
        return pid

    def approve(self, pid, user="7"):  # what the API does
        self.rows[pid].update(status="approved", by=user)

    def approved(self):
        return [
            StoredProposal(
                id=pid,
                action=r["params"]["action"],
                model=(r["params"]["model"]["name"], r["params"]["model"]["version"]),
                params={k: r["params"][k] for k in ("signal", "schedule") if k in r["params"]},
                evidence=r["params"]["evidence"],
                rationale=None,
                created_by=r["agent"],
                decided_by=r["by"],
            )
            for pid, r in self.rows.items()
            if r["status"] == "approved"
        ]

    def mark(self, pid, status):
        if self.broken:
            raise RuntimeError("database down")
        self.rows[pid]["status"] = status
        self.marks.append((pid, status))


def promote(orch, model=CAND):
    return orch.create_proposal(
        {
            "action": "promote",
            "model": model_ref(model),
            "evidence": [{"type": "comparison", "id": "c1"}],
        }
    )


def test_the_proposal_id_is_the_row_id():
    orch, store = build(frames=5), FakeStore()
    orch.store = store
    assert promote(orch) == {"proposal_id": "100", "status": "proposed"}
    assert store.rows[100]["agent"] == "model_ops"


def test_nothing_is_applied_until_a_person_approves_in_the_store():
    orch, store = build(frames=5), FakeStore()
    orch.store = store
    promote(orch)
    assert orch.apply_approved() == []
    assert orch.registry.models[CAND].state == "shadow"
    store.approve(100)
    (done,) = orch.apply_approved()
    assert (done.status, done.decided_by) == ("applied", "7")
    assert orch.registry.models[CAND].state == "live"
    assert store.rows[100]["status"] == "applied"
    assert orch.apply_approved() == []  # applied once only


def test_a_proposal_made_before_a_restart_is_applied_from_its_row():
    first, store = build(frames=5), FakeStore()
    first.store = store
    promote(first)
    store.approve(100)
    after_restart = build(frames=5)  # empty proposal list, same registry state
    after_restart.store = store
    (done,) = after_restart.apply_approved()
    assert done.status == "applied" and after_restart.registry.models[CAND].state == "live"


def test_a_proposal_that_cannot_be_applied_is_written_back_as_failed():
    orch, store = build(frames=5), FakeStore()
    orch.store = store
    promote(orch)
    orch.registry.transition(CAND, "disabled", "t")  # went stale before approval
    store.approve(100)
    (done,) = orch.apply_approved()
    assert (done.status, done.error) == ("failed", "model.bad_transition")
    assert store.rows[100]["status"] == "failed"


def test_a_lost_write_back_is_retried_and_never_applied_twice():
    orch, store = build(frames=5), FakeStore()
    orch.store = store
    promote(orch)
    store.approve(100)
    store.broken = True
    orch.apply_approved()  # applied in memory, the row could not be updated
    assert store.rows[100]["status"] == "approved"
    store.broken = False
    assert orch.apply_approved() == []  # not applied again...
    assert store.rows[100]["status"] == "applied"  # ...but the outcome is recorded now
    assert orch.registry.audit[-1]["action"] == "proposal.applied"
    assert [a["action"] for a in orch.registry.audit].count("proposal.applied") == 1


def test_the_tool_api_listens_where_the_api_expects_it():
    assert tool_api_port({}) == 8100
    assert tool_api_port({"TOOL_API_PORT": "9000"}) == 9000
    assert tool_api_port({"ORCHESTRATOR_PORT": "9001"}) == 9001  # the older name still works
    assert tool_api_port({"TOOL_API_PORT": "", "ORCHESTRATOR_PORT": ""}) == 8100
