from barn_detection import __version__
from barn_detection.main import main


def test_version(capsys):
    assert __version__
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == __version__


def test_no_command_prints_help(capsys):
    assert main([]) == 0
    assert "barn-detection" in capsys.readouterr().out
