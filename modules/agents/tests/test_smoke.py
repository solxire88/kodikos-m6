import json

import pytest

from barn_agents import __version__
from barn_agents.main import main


def test_version():
    assert __version__


def test_no_command_prints_help_and_exits_cleanly(capsys):
    assert main([]) == 0
    assert "explain" in capsys.readouterr().out


def run_json(capsys, *argv):
    assert main(list(argv)) == 0
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_explain_on_a_scenario_without_llm_prints_the_template(capsys, locale):
    out = run_json(capsys, "explain", "--scenario", "lameness_4127", "--no-llm", "--locale", locale)
    assert (out["generated_by"], out["status"], out["cow_id"]) == ("template", "fallback", "4127")
    assert "4127" in out["rendered"]


def test_briefing_on_a_scenario(capsys):
    out = run_json(capsys, "briefing", "--scenario", "lameness_4127", "--no-llm")
    assert "Cow 4127" in out["rendered"]


def test_explain_needs_an_alert(capsys):
    with pytest.raises(SystemExit):
        main(["explain", "--no-llm"])
