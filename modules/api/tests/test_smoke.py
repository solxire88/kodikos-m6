from fastapi.testclient import TestClient

from barn_api import __version__
from barn_api.app import create_app
from barn_api.main import main


def test_version_flag():
    assert main(["--version"]) == 0


def test_health():
    client = TestClient(create_app())
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": __version__}
