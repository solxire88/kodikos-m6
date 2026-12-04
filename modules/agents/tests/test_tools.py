import httpx
import pytest

from barn_agents.testing import STUB_BASE_URL, load_scenario, stub_client
from barn_agents.tools import ToolClient, ToolError, collect_sources

TOOLS = load_scenario("lameness_4127")["tools"]


def client(agent="herd_insights", results=TOOLS, **providers) -> ToolClient:
    return ToolClient(agent, {"api": stub_client(results), **providers})


def refused(tools: ToolClient, tool: str, params: dict) -> str:
    with pytest.raises(ToolError) as err:
        tools.call(tool, params)
    return err.value.key


def test_allowed_call_returns_the_validated_result_and_is_logged():
    tools = client()
    result = tools.call("alert_evidence", {"alert_id": "77"})
    assert result["cow_id"] == "4127"
    call = tools.calls[0]
    assert (call.tool, call.params, call.ok) == ("alert_evidence", {"alert_id": "77"}, True)
    assert {"type": "series", "id": "4127:lying_min:2026-12-03"} in call.sources


def test_unknown_tool():
    assert refused(client(), "run_sql", {"query": "select 1"}) == "tool.unknown"


def test_agent_outside_the_allowlist_is_refused_before_any_request():
    sent = []

    def spy(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={})

    http = httpx.Client(transport=httpx.MockTransport(spy), base_url=STUB_BASE_URL)
    tools = ToolClient("herd_insights", {"api": http, "orchestrator": http})
    assert refused(tools, "create_proposal", {}) == "tool.not_allowed"
    assert refused(ToolClient("supervisor", {"api": http}), "cow_notes", {"cow_id": "1"}) == (
        "tool.not_allowed"
    )
    assert sent == []


@pytest.mark.parametrize(
    "params",
    [{}, {"alert_id": 77}, {"alert_id": "77", "query": "select *"}],
)
def test_params_must_match_the_schema_exactly(params):
    assert refused(client(), "alert_evidence", params) == "tool.invalid_params"


def test_param_limits_come_from_the_schema():
    tools = client()
    assert refused(tools, "cow_notes", {"cow_id": "4127", "days": 9999}) == "tool.invalid_params"
    assert refused(tools, "cow_notes", {"cow_id": "bad id!"}) == "tool.invalid_params"


def test_refused_calls_are_logged_with_their_key():
    tools = client()
    refused(tools, "create_proposal", {})
    assert [(c.tool, c.ok, c.error) for c in tools.calls] == [
        ("create_proposal", False, "tool.not_allowed")
    ]


def test_provider_without_a_client_is_unavailable():
    tools = ToolClient("model_ops", {"api": stub_client({})})
    assert refused(tools, "list_models", {}) == "tool.unavailable"


def test_supervisor_delegate_is_local_not_http():
    tools = ToolClient("supervisor", {"api": stub_client({})})
    params = {"to": "herd_insights", "task": "briefing", "locale": "en"}
    assert refused(tools, "delegate", params) == "tool.unavailable"


def test_http_failure_is_unavailable():
    assert refused(client(results={}), "alert_evidence", {"alert_id": "1"}) == "tool.unavailable"


def test_result_that_breaks_the_contract_is_rejected():
    bad = {"alert_evidence": {"alert_id": "77", "cow_id": "4127"}}  # no alert_type or evidence
    assert refused(client(results=bad), "alert_evidence", {"alert_id": "77"}) == (
        "tool.invalid_result"
    )


def test_get_sends_params_as_a_query_with_lowercase_booleans():
    seen = {}

    def handler(params):
        seen.update(params)
        return {"notes": []}

    client(results={"cow_notes": handler}).call(
        "cow_notes", {"cow_id": "4127", "days": 7, "include_pinned": False}
    )
    assert seen == {"cow_id": "4127", "days": "7", "include_pinned": "false"}


def test_post_sends_json_to_the_orchestrator():
    seen = {}

    def handler(params):
        seen.update(params)
        return {"proposal_id": "p1", "status": "proposed"}

    orchestrator = stub_client({"create_proposal": handler})
    tools = ToolClient("model_ops", {"orchestrator": orchestrator})
    params = {
        "action": "promote",
        "model": {"name": "cow-counter", "version": "2"},
        "evidence": [{"type": "comparison", "id": "c1"}],
    }
    assert tools.call("create_proposal", params)["status"] == "proposed"
    assert seen == params


def test_collect_sources_walks_nested_results_without_duplicates():
    node = {
        "a": {"source": {"type": "note", "id": "1"}},
        "b": [{"source": {"type": "note", "id": "1"}}],
    }
    assert collect_sources(node) == [{"type": "note", "id": "1"}]
