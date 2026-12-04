from barn_ingest import __version__
from barn_ingest.main import main


def test_version():
    assert __version__


def test_main_exits_cleanly():
    assert main([]) == 0
