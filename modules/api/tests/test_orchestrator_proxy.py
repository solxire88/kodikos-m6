"""/orchestrator/* proxies the orchestrator tool API with the API's own model_ops token.

A tiny fake orchestrator (real HTTP, canned replies) stands in for it; no database is needed
for the not-configured and unreachable cases, which fail before a user lookup matters.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from barn_api import auth as auth_mod
from barn_api.app import create_app
from barn_api.settings import Settings

SEEN: list[dict] = []


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        SEEN.append(
            {
                "path": url.path,
                "query": parse_qs(url.query),
                "token": self.headers.get("X-Agent-Token"),
            }
        )
        if self.headers.get("X-Agent-Token") != "tok-ops":
            return self._reply(401, {"key": "auth.token_invalid"})
        if url.path == "/tools/list_models":
            return self._reply(
                200,
                {
                    "models": [
                        {
                            "model": {"name": "mock", "version": "1"},
                            "state": "live",
                            "capabilities": ["detection"],
                            "bound_signals": ["detection"],
                            "source": "demo",
                        }
                    ]
                },
            )
        if url.path == "/tools/model_health":
            model = json.loads(SEEN[-1]["query"]["model"][0])
            if model["name"] == "ghost":
                return self._reply(404, {"key": "model.unknown"})
            return self._reply(
                200,
                {
                    "model": model,
                    "window": {"from": "a", "to": "b"},
                    "counters": {"frames": 3},
                    "watchdog": "ok",
                },
            )
        self._reply(404, {"key": "tool.unknown"})

    def _reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # silence
        pass


@pytest.fixture(scope="module")
def fake_url() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def client(tmp_path, url="", token="tok-ops") -> TestClient:
    settings = Settings(
        "site-test", "", tmp_path, "x" * 32, orchestrator_url=url, orchestrator_token=token
    )
    app = create_app(settings)
    # these routes only need *a* signed-in user; the proxy itself is what is under test
    user = auth_mod.CurrentUser(
        id=1, site_id="site-test", username="u", display_name=None, locale="en", role="staff"
    )
    app.dependency_overrides[auth_mod.current_user] = lambda: user
    return TestClient(app)


def test_lists_models_in_the_contract_shape(tmp_path, fake_url):
    resp = client(tmp_path, fake_url).get("/api/v1/orchestrator/models")
    assert resp.status_code == 200, resp.text
    assert resp.json() == [
        {
            "model": {"name": "mock", "version": "1"},
            "state": "live",
            "capabilities": ["detection"],
            "bound_signals": ["detection"],
        }
    ]
    assert SEEN[-1]["token"] == "tok-ops"


def test_model_health_passes_the_model_and_window(tmp_path, fake_url):
    resp = client(tmp_path, fake_url).get(
        "/api/v1/orchestrator/models/mock/1/health", params={"window_h": 6}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["counters"] == {"frames": 3} and resp.json()["watchdog"] == "ok"
    assert json.loads(SEEN[-1]["query"]["window_h"][0]) == 6


def test_unknown_model_is_a_404_with_the_orchestrators_key(tmp_path, fake_url):
    resp = client(tmp_path, fake_url).get("/api/v1/orchestrator/models/ghost/1/health")
    assert resp.status_code == 404 and resp.json()["key"] == "model.unknown"


def test_a_refused_token_is_a_502_not_a_leak_of_the_login_state(tmp_path, fake_url):
    resp = client(tmp_path, fake_url, token="wrong").get("/api/v1/orchestrator/models")
    assert resp.status_code == 502 and resp.json()["key"] == "orchestrator.refused"


def test_not_configured_and_unreachable_have_their_own_keys(tmp_path):
    assert client(tmp_path).get("/api/v1/orchestrator/models").json()["key"] == (
        "orchestrator.not_configured"
    )
    down = client(tmp_path, "http://127.0.0.1:1").get("/api/v1/orchestrator/models")
    assert down.status_code == 502 and down.json()["key"] == "orchestrator.unreachable"


def test_comparisons_are_not_stored(tmp_path, fake_url):
    resp = client(tmp_path, fake_url).get("/api/v1/orchestrator/comparisons/abc")
    assert resp.status_code == 404 and resp.json()["key"] == "orchestrator.comparison_unknown"


def test_needs_a_session(tmp_path, fake_url):
    settings = Settings("site-test", "", tmp_path, "x" * 32, orchestrator_url=fake_url)
    assert TestClient(create_app(settings)).get("/api/v1/orchestrator/models").status_code == 401
