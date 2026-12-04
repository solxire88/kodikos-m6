from barn_docs_worker import __version__
from barn_docs_worker.main import main


def test_version():
    assert __version__


def test_main_prints_version():
    assert main(["--version"]) == 0


def test_main_needs_a_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main([]) == 2
