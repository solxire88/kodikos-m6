from barn_vision import __version__
from barn_vision.main import main


def test_version():
    assert __version__


def test_main_exits_cleanly():
    assert main([]) == 0
