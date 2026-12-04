from __PKG__ import __version__
from __PKG__.main import main


def test_version():
    assert __version__


def test_main_exits_cleanly():
    assert main([]) == 0
