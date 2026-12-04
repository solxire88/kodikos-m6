"""Alerts, herd and system status against a throwaway migrated database (simulated data).

Skipped unless TEST_DATABASE_URL is set. Responses are checked against the contract models.
"""

import threading
import time
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from barn_api.app import create_app
from barn_api.routes.alerts import alert_events
from barn_api.security import hash_password
from barn_api.settings import Settings
from barn_contracts.http_models import (
    Alert,
    AlertDetail,
    AlertFeedback,
    AttentionItem,
    DataGap,
    HerdOverview,
    SystemStatus,
)
from barn_testkit.db import migrated_database, require_test_db

PASSWORD = "sim-password-123"
SITE = "site-alerts"

LYING = {"signal": "lying_min", "value": 820, "baseline_low": 600, "baseline_high": 720}


def _alert(conn, cow_id, type_, severity, score, *, status="open", evidence=None) -> int:
    return conn.execute(
        "INSERT INTO alert (site_id, cow_id, type, severity, score, status, title_key,"
        " title_params, evidence, rule_version, dedup_key, source)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'r1', %s, 'sim') RETURNING id",
        (
            SITE,
            cow_id,
            type_,
            severity,
            score,
            status,
            f"alert.{type_.removeprefix('possible_')}.title",
            Jsonb({"cow": cow_id}),
            Jsonb(evidence if evidence is not None else [LYING]),
            f"{cow_id}:{type_}:{score}",
        ),
    ).fetchone()[0]


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Sim barn')", (SITE,))
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES (%s, 'staff1', %s, 'staff')",
                (SITE, hash_password(PASSWORD)),
            )
            for cow_id, status in [("4127", "lactating"), ("4128", "dry"), ("4129", "sold")]:
                conn.execute(
                    "INSERT INTO cow (site_id, cow_id, farm_number, status)"
                    " VALUES (%s, %s, %s, %s)",
                    (SITE, cow_id, cow_id, status),
                )
            conn.execute(
                "INSERT INTO system_health (site_id, ts, source, component, status)"
                " VALUES (%s, now(), 'sim', 'ingest', 'ok')",
                (SITE,),
            )
            conn.execute(
                "INSERT INTO device (site_id, device_id, kind) VALUES (%s, 'wear-1', 'wearable')",
                (SITE,),
            )
            conn.execute(
                "INSERT INTO device_status (site_id, ts, source, device_id, device_kind, status,"
                " battery_pct) VALUES (%s, now(), 'sim', 'wear-1', 'wearable', 'online', 81)",
                (SITE,),
            )
            conn.execute(
                "INSERT INTO data_gap (site_id, scope, from_ts, reason_key)"
                " VALUES (%s, 'cam1', now() - interval '20 minutes', 'gap.reason.no_frames')",
                (SITE,),
            )
        yield url


@pytest.fixture(scope="module")
def client(db_url: str, tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    settings = Settings(SITE, db_url, tmp_path_factory.mktemp("docs"), "x" * 32)
    c = TestClient(create_app(settings))
    resp = c.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    c.headers["Authorization"] = f"Bearer {resp.json()['token']}"
    return c


@pytest.fixture(scope="module")
def alerts(db_url: str) -> dict[str, int]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        return {
            "watch": _alert(conn, "4127", "possible_heat", "watch", 9.0),
            "urgent": _alert(
                conn,
                "4128",
                "possible_lameness",
                "urgent",
                2.0,
                evidence={
                    "items": [LYING, {"signal": "telepathy"}],
                    "reasons": [{"key": "alert.reason.lying_up", "params": {"days": 2}}],
                },
            ),
            "warn": _alert(conn, "4127", "possible_illness", "warn", 5.0),
            "closed": _alert(conn, "4128", "possible_heat", "warn", 7.0, status="resolved"),
        }


def test_attention_list_is_ranked_by_severity_then_score(client, alerts):
    resp = client.get("/api/v1/herd/attention")
    assert resp.status_code == 200, resp.text
    items = [AttentionItem.model_validate(i) for i in resp.json()["items"]]
    assert [i.alert_id for i in items] == [alerts["urgent"], alerts["warn"], alerts["watch"]]
    assert [i.rank for i in items] == [1, 2, 3]
    assert items[0].reasons[0].key == "alert.reason.lying_up"


def test_herd_overview(client, alerts):
    resp = client.get("/api/v1/herd/overview")
    assert resp.status_code == 200, resp.text
    overview = HerdOverview.model_validate(resp.json())
    assert overview.cows_total == 2  # sold cows are not in the herd
    assert overview.cows_by_status == {"lactating": 1, "dry": 1, "sold": 1}
    assert overview.open_alerts.model_dump() == {"watch": 1, "warn": 1, "urgent": 1}
    assert overview.simulated is True
    assert overview.data_health == "degraded"  # the open cam1 gap
    assert [g.scope for g in overview.active_gaps] == ["cam1"]


def test_alert_list_filters_and_pages(client, alerts):
    resp = client.get("/api/v1/alerts", params={"status": "open", "limit": 2})
    body = resp.json()
    assert resp.status_code == 200 and len(body["items"]) == 2 and body["next_cursor"]
    for item in body["items"]:
        Alert.model_validate(item)
    rest = client.get(
        "/api/v1/alerts", params={"status": "open", "limit": 2, "cursor": body["next_cursor"]}
    ).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None
    by_cow = client.get("/api/v1/alerts", params={"cow_id": "4128"}).json()["items"]
    assert {a["id"] for a in by_cow} == {alerts["urgent"], alerts["closed"]}


def test_alert_detail_keeps_valid_evidence_only(client, alerts):
    resp = client.get(f"/api/v1/alerts/{alerts['urgent']}")
    assert resp.status_code == 200, resp.text
    detail = AlertDetail.model_validate(resp.json())
    assert [e.signal for e in detail.evidence] == ["lying_min"]
    assert detail.title.key == "alert.lameness.title"
    assert detail.clips == [] and detail.notes == [] and detail.feedback == []
    missing = client.get("/api/v1/alerts/999999")
    assert missing.status_code == 404 and missing.json()["key"] == "error.alert.not_found"


def test_acknowledge_and_feedback(client, alerts):
    first = client.post(f"/api/v1/alerts/{alerts['watch']}/acknowledge")
    assert first.status_code == 200, first.text
    assert Alert.model_validate(first.json()).status == "acknowledged"
    again = client.post(f"/api/v1/alerts/{alerts['watch']}/acknowledge")
    assert again.status_code == 200  # idempotent
    closed = client.post(f"/api/v1/alerts/{alerts['closed']}/acknowledge")
    assert closed.status_code == 409 and closed.json()["key"] == "error.alert.closed"

    fb = client.post(
        f"/api/v1/alerts/{alerts['warn']}/feedback",
        json={"label": "vet_called", "comment": "الطبيب سيأتي غدًا"},
    )
    assert fb.status_code == 201, fb.text
    assert AlertFeedback.model_validate(fb.json()).label == "vet_called"
    bad = client.post(f"/api/v1/alerts/{alerts['warn']}/feedback", json={"label": "maybe"})
    assert bad.status_code == 422
    detail = client.get(f"/api/v1/alerts/{alerts['warn']}").json()
    assert [f["label"] for f in detail["feedback"]] == ["vet_called"]
    assert detail["status"] == "open"  # feedback does not close or acknowledge


def test_system_status_and_gaps(client):
    resp = client.get("/api/v1/system/status")
    assert resp.status_code == 200, resp.text
    status = SystemStatus.model_validate(resp.json())
    by_name = {c.component: c for c in status.components}
    assert by_name["ingest"].status == "ok" and by_name["ingest"].kind == "service"
    assert by_name["wear-1"].status == "ok" and by_name["wear-1"].battery_pct == 81
    assert "disk" in by_name and status.disk_usage_pct is not None
    assert status.overall == "degraded" and status.simulated is True
    gaps = [DataGap.model_validate(g) for g in client.get("/api/v1/system/gaps").json()]
    assert [g.scope for g in gaps] == ["cam1"] and gaps[0].reason.key == "gap.reason.no_frames"


def test_stream_forwards_alert_changes(db_url, alerts):
    query_conn = psycopg.connect(db_url, row_factory=dict_row, autocommit=True)
    events = alert_events(query_conn, db_url, SITE, since=None, heartbeat=0.5)
    assert next(events).startswith("retry:")
    assert next(events).startswith("event: heartbeat")

    def change_later() -> None:
        time.sleep(0.2)
        with psycopg.connect(db_url, autocommit=True) as conn:
            conn.execute(
                "UPDATE alert SET score = 11, updated_at = now() WHERE id = %s", (alerts["urgent"],)
            )

    threading.Thread(target=change_later).start()
    for _ in range(10):  # skip heartbeats until the change arrives
        chunk = next(events)
        if chunk.startswith("event: alert"):
            break
    events.close()
    assert f'"id":{alerts["urgent"]}' in chunk
    assert '"event":"updated"' in chunk
    assert "\nid: " in chunk  # resume id
    assert query_conn.closed  # the generator closes its connections
