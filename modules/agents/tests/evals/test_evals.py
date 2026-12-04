"""Golden evals (EN + AR): a scripted LLM and stubbed tools, one JSON case per behaviour.

A case names a scenario (fixtures/scenarios), a locale, what the fake LLM says (`llm`: text, or
`"down"`), and what must come out. Template output is compared word for word, so a change to
a message catalog shows up here as a diff to review.
"""

import json
from pathlib import Path

import pytest

from barn_agents.insights import AGENT, explain_alert
from barn_agents.runlog import MemoryRunLog
from barn_agents.testing import FakeLLM, llm_down, load_scenario, stub_client
from barn_agents.tools import ToolClient

CASES = sorted((Path(__file__).parent / "cases").glob("*.json"))


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_golden_case(path):
    case = json.loads(path.read_text("utf-8"))
    scenario = load_scenario(case["scenario"])
    tools = ToolClient(AGENT, {"api": stub_client(scenario["tools"])})
    llm = llm_down() if case["llm"] == "down" else FakeLLM(case["llm"])
    log = MemoryRunLog()

    result = explain_alert(scenario["alert_id"], case["locale"], tools, llm, log)

    want = case["expect"]
    assert (result.generated_by, result.status) == (want["generated_by"], want["status"])
    assert log.runs[0].status == want["status"]
    if "text" in want:
        assert result.render() == want["text"]
    for v in want.get("violations", []):
        assert v in result.violations
    if "cited" in want:
        assert [f"{c['type']}:{c['id']}" for c in result.citations] == want["cited"]
