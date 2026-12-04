from barn_orchestrator import __version__
from barn_orchestrator.main import main


def test_version():
    assert __version__


def test_main_without_a_command_prints_help_and_exits_cleanly():
    assert main([]) == 0


def test_demo_runs(capsys):
    assert main(["demo"]) == 0
    assert '"status": "applied"' in capsys.readouterr().out


def test_serve_needs_a_token(monkeypatch):
    monkeypatch.delenv("AGENT_TOKEN_MODEL_OPS", raising=False)
    assert main(["serve"]) == 2
