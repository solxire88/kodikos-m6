"""HTTP behaviour that needs no database: auth gate and problem+json errors."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from barn_api.app import create_app
from barn_api.security import issue_token
from barn_api.settings import Settings
from barn_contracts.http_models import Problem

SECRET = "t" * 32


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        site_id="site-test", database_url="", document_store=tmp_path, session_secret=SECRET
    )
    return TestClient(create_app(settings))


PROTECTED = [
    ("get", "/api/v1/auth/me"),
    ("post", "/api/v1/auth/logout"),
    ("get", "/api/v1/cows"),
    ("post", "/api/v1/cows"),
    ("get", "/api/v1/cows/4127"),
    ("get", "/api/v1/cows/4127/timeline"),
    ("get", "/api/v1/cows/4127/notes"),
    ("patch", "/api/v1/notes/1"),
    ("get", "/api/v1/cows/4127/documents"),
    ("get", "/api/v1/documents/1/content"),
    ("post", "/api/v1/imports/records?kind=cows"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_routes_need_a_session(client, method, path):
    resp = client.request(method, path)
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.headers["www-authenticate"] == "Bearer"
    problem = Problem.model_validate(resp.json())
    assert problem.key == "error.auth.required"


def test_bad_or_expired_token_is_rejected(client):
    expired, _ = issue_token(SECRET, 1, ttl_seconds=60, now=0)
    for token in ("garbage", expired, issue_token("other" * 8, 1, 60)[0]):
        resp = client.get("/api/v1/cows", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 401
        assert resp.json()["key"] == "error.auth.invalid_session"


def test_cookie_token_is_read_before_the_database(client):
    token, _ = issue_token(SECRET, 1, ttl_seconds=60)
    client.cookies.set("barn_session", token)
    resp = client.get("/api/v1/cows")
    # Valid session, but no DATABASE_URL in this test: the next step is the database.
    assert resp.status_code == 503
    assert resp.json()["key"] == "error.db.unavailable"


def test_login_without_database_is_a_problem(client):
    resp = client.post("/api/v1/auth/login", json={"username": "a", "password": "b"})
    assert resp.status_code == 503
    assert Problem.model_validate(resp.json()).key == "error.db.unavailable"


def test_unknown_route_is_a_problem(client):
    resp = client.get("/api/v1/nowhere")
    assert resp.status_code == 404
    assert resp.json()["key"] == "error.http.404"


def test_health_needs_no_session(client):
    assert client.get("/api/v1/health").status_code == 200
