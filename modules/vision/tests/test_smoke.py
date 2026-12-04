import json

from barn_vision import __version__
from barn_vision.main import main


def test_version():
    assert __version__


def test_main_without_a_command_prints_help_and_exits_cleanly():
    assert main([]) == 0


def test_demo_prints_valid_json_lines(capsys):
    assert main(["demo", "--frames", "4", "--cam-dead-after", "2"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    topics = [m["topic"] for m in lines]
    assert topics.count("barn/site-dev/cam/cam1/obs/v1") == 2
    assert lines[-1]["payload"]["status"] == "down"
