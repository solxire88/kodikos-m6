"""Phase 3 without a database: series maths, agent tool gate, new routes need a session."""

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from barn_api.agent_auth import ALLOWED
from barn_api.app import create_app
from barn_api.errors import ApiError
from barn_api.security import issue_token
from barn_api.series import BUCKETS, METRICS, baseline_band, check_window, value_column
from barn_api.settings import Settings, parse_agent_tokens
from barn_contracts.http_models import Metric

SECRET = "t" * 32
HERD_TOKEN, RECORDS_TOKEN = "herd-token-0123456789", "records-token-0123456789"
DAY0 = datetime(2026, 11, 1, tzinfo=UTC)

# ---------------------------------------------------------------- series


def test_every_contract_metric_has_a_spec():
    assert {m.value for m in Metric} == set(METRICS)


def test_time_metrics_are_stored_in_seconds_and_served_in_minutes():
    spec = METRICS["feeding_min"]
    assert (spec.stored, spec.scale, spec.unit) == ("feeding_s", 1 / 60, "min")


def test_coverage_reads_the_coverage_column_in_every_table():
    assert {value_column("coverage", b) for b in BUCKETS} == {"coverage"}
    assert value_column("steps", "1m") == "value"
    assert value_column("steps", "1h") == "sum_value"
    assert value_column("activity_index", "1d") == "avg_value"


def test_baseline_needs_enough_history():
    history = {DAY0 + timedelta(days=d): 100.0 for d in range(4)}
    assert baseline_band(history, DAY0 + timedelta(days=4), "1d") is None


def test_baseline_band_is_mean_plus_minus_two_sd_of_earlier_days():
    values = [90.0, 110.0, 90.0, 110.0, 90.0, 110.0]
    history = {DAY0 + timedelta(days=d): v for d, v in enumerate(values)}
    low, high = baseline_band(history, DAY0 + timedelta(days=6), "1d")
    assert (low, high) == pytest.approx((80.0, 120.0))  # mean 100, sd 10


def test_hourly_band_uses_the_same_hour_on_earlier_days():
    noon = DAY0.replace(hour=12)
    history = {noon - timedelta(days=d): 50.0 for d in range(1, 8)}
    history[noon - timedelta(hours=1)] = 999.0  # another hour must not leak in
    assert baseline_band(history, noon, "1h") == pytest.approx((50.0, 50.0))


def test_minute_buckets_have_no_band():
    history = {DAY0 + timedelta(minutes=m): 1.0 for m in range(30)}
    assert baseline_band(history, DAY0 + timedelta(minutes=30), "1m") is None


def test_window_must_be_forward_and_bounded():
    with pytest.raises(ApiError) as bad:
        check_window("1h", DAY0, DAY0)
    assert bad.value.key == "error.series.bad_window"
    with pytest.raises(ApiError) as big:
        check_window("1m", DAY0, DAY0 + timedelta(days=30))
    assert big.value.key == "error.series.window_too_large"
    check_window("1h", DAY0, DAY0 + timedelta(days=30))


# ---------------------------------------------------------------- settings


def test_agent_tokens_map_token_to_agent():
    parsed = parse_agent_tokens("herd_insights=abc, records=def,broken,empty=")
    assert parsed == {"abc": "herd_insights", "def": "records"}
    assert parse_agent_tokens("") == {}


# ---------------------------------------------------------------- agent tool gate


def _client(tmp_path: Path, tokens: dict[str, str]) -> TestClient:
    settings = Settings(
        site_id="site-test",
        database_url="",
        document_store=tmp_path,
        session_secret=SECRET,
        agent_tokens=tokens,
    )
    return TestClient(create_app(settings))


@pytest.fixture
def tools(tmp_path: Path) -> TestClient:
    return _client(tmp_path, {HERD_TOKEN: "herd_insights", RECORDS_TOKEN: "records"})


def test_allowlist_matches_the_openapi_paths():
    text = (Path(__file__).parents[3] / "contracts/http/openapi.yaml").read_text("utf-8")
    paths = set(re.findall(r"^  /agent-tools/(\w+):", text, flags=re.MULTILINE))
    assert paths == set(ALLOWED)


def test_tools_are_off_without_tokens(tmp_path):
    resp = _client(tmp_path, {}).get("/api/v1/agent-tools/attention_list")
    assert (resp.status_code, resp.json()["key"]) == (503, "error.agent.tools_disabled")


@pytest.mark.parametrize("headers", [{}, {"X-Agent-Token": "nope"}, {"X-Agent-Token": ""}])
def test_tools_need_a_known_token(tools, headers):
    resp = tools.get("/api/v1/agent-tools/attention_list", headers=headers)
    assert (resp.status_code, resp.json()["key"]) == (401, "error.agent.invalid_token")


def test_a_session_token_is_not_an_agent_token(tools):
    session, _ = issue_token(SECRET, 1, 3600)
    resp = tools.get(
        "/api/v1/agent-tools/attention_list", headers={"Authorization": f"Bearer {session}"}
    )
    assert resp.status_code == 401


def test_agent_may_only_call_tools_on_its_allowlist(tools):
    # attention_list is Herd Insights only; read_document_text is Records only.
    r1 = tools.get("/api/v1/agent-tools/attention_list", headers={"X-Agent-Token": RECORDS_TOKEN})
    assert (r1.status_code, r1.json()["key"]) == (403, "error.agent.tool_not_allowed")
    r2 = tools.get(
        "/api/v1/agent-tools/read_document_text?document_id=1",
        headers={"X-Agent-Token": HERD_TOKEN},
    )
    assert r2.status_code == 403
    draft = tools.post(
        "/api/v1/agent-tools/create_draft_event", json={}, headers={"X-Agent-Token": HERD_TOKEN}
    )
    assert draft.status_code == 403


def test_a_valid_token_goes_on_to_the_database(tools):
    resp = tools.get("/api/v1/agent-tools/attention_list", headers={"X-Agent-Token": HERD_TOKEN})
    assert (resp.status_code, resp.json()["key"]) == (503, "error.db.unavailable")


# ---------------------------------------------------------------- new routes need a session


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/proposals"),
        ("get", "/api/v1/proposals/1"),
        ("post", "/api/v1/proposals/1/approve"),
        ("post", "/api/v1/proposals/1/reject"),
        ("get", "/api/v1/herd/series?metric=feeding_min"),
        ("get", "/api/v1/cows/4127/series?metric=feeding_min"),
    ],
)
def test_new_routes_need_a_session(tools, method, path):
    resp = getattr(tools, method)(path)
    assert (resp.status_code, resp.json()["key"]) == (401, "error.auth.required")


# ---------------------------------------------------------------- series route logic (no database)


def test_cow_series_route_scales_minutes_and_adds_the_band(tmp_path, monkeypatch):
    from barn_api import auth, db
    from barn_api.routes import series as series_routes

    start = datetime(2026, 11, 10, tzinfo=UTC)
    # 6 earlier days of 600 s and 360 s alternating, then the window's first day at 120 s.
    rows = [
        {
            "ts": start - timedelta(days=6 - i),
            "value": 600.0 if i % 2 else 360.0,
            "coverage": 1.0,
            "source": "sim",
        }
        for i in range(6)
    ] + [{"ts": start, "value": 120.0, "coverage": 0.5, "source": "sim"}]
    monkeypatch.setattr(series_routes, "_query", lambda *a, **k: rows)
    monkeypatch.setattr(series_routes, "require_cow", lambda *a, **k: {})

    app = create_app(Settings("site-test", "", tmp_path, SECRET))
    app.dependency_overrides[auth.current_user] = lambda: auth.CurrentUser(
        1, "site-test", "u", None, "en", "staff"
    )
    app.dependency_overrides[db.get_conn] = lambda: None
    resp = TestClient(app).get(
        "/api/v1/cows/4127/series",
        params={"metric": "feeding_min", "bucket": "1d", "from": start.isoformat()},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["unit"] == "min" and body["source"] == "sim"
    (point,) = body["points"]  # earlier days feed the band but are not returned
    assert point["value"] == pytest.approx(2.0)  # 120 s
    # mean of (6, 10, 6, 10, 6, 10) = 8 min, sd 2 -> band 4..12
    assert (point["baseline_low"], point["baseline_high"]) == pytest.approx((4.0, 12.0))
    assert point["coverage"] == 0.5


def test_tool_results_use_the_contract_field_names_not_python_aliases():
    """`window.from` is a Python keyword: the model field is `from_`, the wire name is `from`."""
    from barn_api.routes.agent_tools import _out
    from barn_contracts.agent_tools import HerdStatsResult

    out = _out(
        HerdStatsResult,
        {
            "metric": "coverage",
            "window": {"from": DAY0, "to": DAY0 + timedelta(days=2)},
            "cows": [],
        },
    )
    assert set(out["window"]) == {"from", "to"}
