from datetime import UTC, datetime

import pytest

from barn_agents.messages import catalog, render
from barn_agents.model_ops import AGENT, compare_and_propose, decide, pick_pair
from barn_agents.runlog import MemoryRunLog
from barn_agents.testing import load_scenario, stub_client
from barn_agents.tools import ToolClient, ToolError

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
READ_ONLY = {"list_models", "model_health", "compare_models", "run_replay_check"}


def setup(**overrides):
    tools_data = load_scenario("model_ops_cow_counter")["tools"]
    proposals: list[dict] = []

    def create(params):
        proposals.append(params)
        return {"proposal_id": "501", "status": "proposed"}

    results = {**tools_data, "create_proposal": create, **overrides}
    tools = ToolClient(AGENT, {"orchestrator": stub_client(results)})
    return tools, MemoryRunLog(), proposals


def with_agreement(*values):
    base = load_scenario("model_ops_cow_counter")["tools"]["compare_models"]
    per = [{**s, "agreement": v} for s, v in zip(base["per_signal"], values, strict=True)]
    return {"compare_models": {**base, "per_signal": per}}


def test_agreeing_candidate_gets_a_promote_proposal_with_evidence():
    tools, log, proposals = setup()
    report = compare_and_propose(tools, log, now=NOW)
    assert (report.outcome, report.proposal) == (
        "proposed",
        {"proposal_id": "501", "action": "promote"},
    )
    (sent,) = proposals
    assert sent["action"] == "promote"
    assert sent["model"] == {"name": "cow-counter", "version": "1.1.0"}
    ids = [(e["type"], e["id"]) for e in sent["evidence"]]
    assert ("comparison", "cmp-cow-counter-1") in ids
    assert ("model", "cow-counter:1.1.0") in ids
    assert sent["rationale"]["key"] == "agent.model_ops.rationale.agreement_ok"
    assert sent["rationale"]["params"]["agreement"] == "0.93"  # the worst signal, as returned


def test_the_run_is_logged_and_only_allowed_tools_are_used():
    tools, log, _ = setup()
    report = compare_and_propose(tools, log, now=NOW)
    run = log.runs[0]
    assert (run.agent, run.status, run.locale, run.llm_model) == (AGENT, "ok", None, None)
    assert run.output == report.to_dict()
    assert {c["tool"] for c in run.tool_calls} == READ_ONLY | {"create_proposal"}
    assert all(c["ok"] for c in run.tool_calls)
    assert run.citations == report.citations


def test_low_agreement_opens_no_proposal():
    tools, log, proposals = setup(**with_agreement(0.96, 0.7))
    report = compare_and_propose(tools, log, now=NOW)
    assert (report.outcome, report.proposal, proposals) == ("no_change", None, [])
    assert report.reasons == ["low_agreement"]
    assert "create_proposal" not in {c["tool"] for c in log.runs[0].tool_calls}


def test_failed_replay_check_proposes_disabling_the_candidate():
    replay = load_scenario("model_ops_cow_counter")["tools"]["run_replay_check"]
    bad = {**replay, "contract_valid": False}
    tools, log, proposals = setup(run_replay_check=bad)
    report = compare_and_propose(tools, log, now=NOW)
    assert report.proposal["action"] == "disable"
    assert proposals[0]["model"]["version"] == "1.1.0"
    assert proposals[0]["rationale"]["key"] == "agent.model_ops.rationale.replay_failed"


def test_tripped_candidate_watchdog_proposes_disabling_it():
    health = load_scenario("model_ops_cow_counter")["tools"]["model_health"]
    tools, log, _ = setup(model_health={**health, "watchdog": "tripped"})
    # both models answer with the same tripped health here, so the candidate rule fires first
    assert compare_and_propose(tools, log, now=NOW).proposal["action"] == "disable"


def test_missing_health_or_replay_blocks_a_promotion():
    # the stub answers 404 for tools it does not know, which the agent treats as missing data
    data = load_scenario("model_ops_cow_counter")["tools"]
    keep = {k: data[k] for k in ("list_models", "compare_models")}
    tools = ToolClient(AGENT, {"orchestrator": stub_client(keep)})
    log = MemoryRunLog()
    report = compare_and_propose(tools, log, now=NOW)
    assert report.outcome == "no_change"
    assert set(report.reasons) == {"no_health", "no_replay"}


def test_no_live_model_or_no_candidate_reports_and_does_nothing():
    only_live = {
        "models": [load_scenario("model_ops_cow_counter")["tools"]["list_models"]["models"][0]]
    }
    tools, log, proposals = setup(list_models=only_live)
    report = compare_and_propose(tools, log, now=NOW)
    assert (report.outcome, report.candidate, proposals) == ("no_candidate", None, [])
    assert {c["tool"] for c in log.runs[0].tool_calls} == {"list_models"}


def test_pick_pair_ignores_other_models_and_same_version():
    models = load_scenario("model_ops_cow_counter")["tools"]["list_models"]["models"]
    other = {**models[1], "model": {"name": "other", "version": "9"}}
    assert pick_pair([models[0], other]) is None
    assert pick_pair(models)[1]["model"]["version"] == "1.1.0"


def test_unreadable_comparison_fails_the_run_and_logs_it():
    tools, log, proposals = setup(compare_models={"comparison_id": "x"})
    with pytest.raises(ToolError):
        compare_and_propose(tools, log, now=NOW)
    assert (log.runs[0].status, log.runs[0].error) == ("failed", "tool.invalid_result")
    assert proposals == []


def test_the_window_is_the_last_24_hours():
    seen = {}

    def compare(params):
        seen.update(params)
        return load_scenario("model_ops_cow_counter")["tools"]["compare_models"]

    tools, log, _ = setup(compare_models=compare)
    compare_and_propose(tools, log, now=NOW)
    assert seen["window"] == {"from": "2026-12-03T10:00:00Z", "to": "2026-12-04T10:00:00Z"}


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_the_report_renders_in_both_languages_without_missing_keys(locale):
    tools, log, _ = setup()
    report = compare_and_propose(tools, log, now=NOW)
    text = [render(p["message"], locale) for p in report.paragraphs]
    assert not any(t.startswith("agent.") or "{" in t for t in text), text
    assert "cow-counter 1.1.0" in text[0]
    assert "0.96" in text[1] and "8640" in text[1]


def test_every_model_ops_key_exists_in_both_languages():
    en, ar = catalog("en"), catalog("ar")
    assert [k for k in en if k.startswith("agent.model_ops.")] == [
        k for k in ar if k.startswith("agent.model_ops.")
    ]


def test_decide_never_promotes_on_missing_data():
    cand = {"name": "m", "version": "2"}
    base = {"name": "m", "version": "1"}
    cmp_ = {"per_signal": [{"signal": "s", "agreement": 1.0}]}
    assert decide(cand, base, cmp_, None, None, None).action is None
