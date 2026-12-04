"""Contract tests: inputs and outputs of this module validate against contracts/."""

import pytest

from barn_contracts import errors
from barn_testkit.contracts import examples

SCHEMAS = ["tools"]

VALID = [(s, p, m) for s in SCHEMAS for p, m in examples(s, "valid")]
INVALID = [(s, p, m) for s in SCHEMAS for p, m in examples(s, "invalid")]


@pytest.mark.parametrize(("schema", "path", "msg"), VALID, ids=[p.stem for _, p, _ in VALID])
def test_valid_examples_pass(schema, path, msg):
    assert errors(schema, msg) == []


@pytest.mark.parametrize(("schema", "path", "msg"), INVALID, ids=[p.stem for _, p, _ in INVALID])
def test_invalid_examples_fail(schema, path, msg):
    assert errors(schema, msg) != []


# ---- results and outputs ---------------------------------------------------------------

from barn_agents.insights import AGENT, explain_alert, make_briefing  # noqa: E402
from barn_agents.runlog import MemoryRunLog  # noqa: E402
from barn_agents.testing import llm_down, load_scenario, stub_client  # noqa: E402
from barn_agents.tools import ToolClient  # noqa: E402
from barn_contracts.agent_tools import SourceRef  # noqa: E402

SCENARIOS = ["lameness_4127", "heat_4102_no_context", "injection_4103"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_tool_results_validate_against_tools_schema(name):
    """The stubs are shaped like real tool results: ToolClient validates each one."""
    scenario = load_scenario(name)
    log = MemoryRunLog()
    tools = ToolClient(AGENT, {"api": stub_client(scenario["tools"])})
    explain_alert(scenario["alert_id"], "en", tools, llm_down(), log)
    make_briefing("en", tools, log)
    assert all(c.ok for c in tools.calls), [c.error for c in tools.calls if not c.ok]


@pytest.mark.parametrize("name", SCENARIOS)
def test_citations_in_output_are_source_refs(name):
    scenario = load_scenario(name)
    tools = ToolClient(AGENT, {"api": stub_client(scenario["tools"])})
    result = explain_alert(scenario["alert_id"], "ar", tools, llm_down(), MemoryRunLog())
    for citation in result.citations:
        SourceRef.model_validate(citation)


def test_agent_run_rows_use_the_agent_names_of_the_contract():
    from barn_contracts.agent_tools import Agent

    assert AGENT in {a.value for a in Agent}
