"""Alert and system-status helpers: no database."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from barn_api.alerts import event_kind, ranking, split_evidence
from barn_api.app import create_app
from barn_api.routes.alerts import _parse_event_id, sse
from barn_api.settings import Settings
from barn_api.system import _component, overall

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

SIGNAL = {"signal": "lying_min", "value": 820, "baseline_low": 600, "baseline_high": 720}
REASON = {"key": "alert.reason.lying_up", "params": {"days": 2}}


def test_evidence_as_plain_list():
    parts = split_evidence([SIGNAL], 1)
    assert parts["evidence"][0]["signal"] == "lying_min"
    assert parts["reasons"] == [] and parts["record_context"] == []


def test_evidence_object_with_reasons_and_context():
    raw = {
        "items": [SIGNAL],
        "reasons": [REASON],
        "record_context": [{"label": {"key": "context.days_since_insemination"}}],
    }
    parts = split_evidence(raw, 1)
    assert len(parts["evidence"]) == 1
    assert parts["reasons"] == [REASON]
    assert parts["record_context"][0]["label"]["key"] == "context.days_since_insemination"


def test_invalid_evidence_items_are_dropped_not_fatal():
    raw = {"signals": [SIGNAL, {"signal": "telepathy", "value": 1}], "reasons": ["free text"]}
    parts = split_evidence(raw, 1)
    assert [e["signal"] for e in parts["evidence"]] == ["lying_min"]
    assert parts["reasons"] == []  # English text is not a message key
    assert split_evidence(None, 1) == {"evidence": [], "reasons": [], "record_context": []}


def test_event_kind():
    row = {"status": "open", "closed_at": None, "opened_at": NOW, "updated_at": NOW}
    assert event_kind(row) == "created"
    assert event_kind({**row, "updated_at": NOW + timedelta(minutes=1)}) == "updated"
    assert event_kind({**row, "status": "resolved"}) == "closed"
    assert event_kind({**row, "closed_at": NOW}) == "closed"


def test_ranking_order_clause():
    assert ranking().startswith("CASE severity WHEN 'urgent' THEN 0")
    assert "a.score DESC" in ranking("a")


def test_stale_or_unseen_components_are_unknown_never_ok():
    fresh = _component("ingest", "service", "ok", NOW - timedelta(minutes=1), NOW)
    stale = _component("cam1", "camera", "ok", NOW - timedelta(minutes=30), NOW)
    never = _component("reader-feed-1", "reader", "unknown", None, NOW)
    assert fresh["status"] == "ok" and fresh["message"] is None
    assert stale["status"] == "unknown"
    assert stale["message"] == {"key": "status.stale", "params": {"minutes": 30}}
    assert never["message"]["key"] == "status.never_seen"


def test_overall_status():
    ok = {"status": "ok", "kind": "service"}
    assert overall([ok], []) == "ok"
    assert overall([ok, {"status": "unknown", "kind": "camera"}], []) == "degraded"
    assert overall([ok], [{"id": 1}]) == "degraded"  # an open data gap
    assert overall([{"status": "down", "kind": "service"}], []) == "down"
    assert overall([{"status": "down", "kind": "camera"}], []) == "degraded"


def test_sse_format_and_event_id():
    text = sse("alert", {"a": 1}, "123")
    assert text == 'event: alert\nid: 123\ndata: {"a":1}\n\n'
    assert _parse_event_id("1764849600000000") == datetime(2025, 12, 4, 12, 0, tzinfo=UTC)
    for bad in (None, "", "abc", "-5", "9" * 40):
        assert _parse_event_id(bad) is None


def test_new_routes_need_a_session(tmp_path):
    client = TestClient(create_app(Settings("site-test", "", tmp_path, "x" * 32)))
    for method, path in [
        ("get", "/api/v1/herd/overview"),
        ("get", "/api/v1/herd/attention"),
        ("get", "/api/v1/alerts"),
        ("get", "/api/v1/alerts/stream"),
        ("get", "/api/v1/alerts/1"),
        ("post", "/api/v1/alerts/1/acknowledge"),
        ("post", "/api/v1/alerts/1/feedback"),
        ("get", "/api/v1/system/status"),
        ("get", "/api/v1/system/gaps"),
    ]:
        resp = getattr(client, method)(path)
        assert resp.status_code == 401, path
        assert resp.json()["key"] == "error.auth.required"
