from barn_edge_devices import __version__
from barn_edge_devices.main import main


def test_version():
    assert __version__


def test_main_without_a_command_prints_help_and_exits_cleanly():
    assert main([]) == 0
