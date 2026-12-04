"""Proposals, series, agent tools and the overview counts against a throwaway database.

Skipped unless TEST_DATABASE_URL is set. Simulated data only.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from barn_api.app import create_app
from barn_api.security import hash_password
from barn_api.settings import Settings
from barn_contracts.agent_tools import (
    AttentionListResult,
    CowNotesResult,
    CowSummaryResult,
    CreateDraftEventResult,
    FindCowResult,
    HerdStatsResult,
    SearchReferenceDocumentsResult,
)
from barn_contracts.http_models import HerdOverview, Proposal, ReferenceDocument, Series
from barn_testkit.db import migrated_database, require_test_db

PASSWORD = "sim-password-123"
SITE = "site-p3"
HERD_TOKEN, RECORDS_TOKEN = "herd-token-0123456789", "records-token-0123456789"
SITE_TZ = ZoneInfo("Africa/Algiers")
TODAY = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def _proposal(conn, kind, payload, *, agent="records") -> int:
    return conn.execute(
        "INSERT INTO agent_proposal (site_id, kind, created_by_agent, payload, evidence,"
        " summary_key, summary_params) VALUES (%s, %s, %s, %s, %s, 'proposal.test', '{}')"
        " RETURNING id",
        (SITE, kind, agent, Jsonb(payload), Jsonb([{"type": "note", "id": "1"}])),
    ).fetchone()[0]


def _alert(conn, cow_id, type_, severity, score) -> None:
    conn.execute(
        "INSERT INTO alert (site_id, cow_id, type, severity, score, title_key, evidence,"
        " rule_version, dedup_key, source) VALUES (%s, %s, %s, %s, %s, 'alert.t', '[]', 'r1', %s,"
        " 'sim')",
        (SITE, cow_id, type_, severity, score, f"{cow_id}:{type_}"),
    )


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Sim barn')", (SITE,))
            for name, role in (("staff1", "staff"), ("admin1", "admin")):
                conn.execute(
                    "INSERT INTO app_user (site_id, username, password_hash, role)"
                    " VALUES (%s, %s, %s, %s)",
                    (SITE, name, hash_password(PASSWORD), role),
                )
            for cow_id, name in (("4127", "Noor"), ("4128", "Zahra")):
                conn.execute(
                    "INSERT INTO cow (site_id, cow_id, farm_number, name, status)"
                    " VALUES (%s, %s, %s, %s, 'lactating')",
                    (SITE, cow_id, cow_id, name),
                )
            conn.execute(
                "INSERT INTO cow_tag (site_id, cow_id, tag_id, tag_type)"
                " VALUES (%s, '4127', 'E200-0001', 'uhf_epc')",
                (SITE,),
            )
            # Cow 4127 feeds 10 minutes a day for 20 days, then only 2 minutes yesterday.
            # Cow 4128 feeds 20 minutes a day and is missing the day before yesterday.
            for back in range(1, 21):
                day = TODAY - timedelta(days=back)
                for cow_id, minutes, skip in (
                    ("4127", 2 if back == 1 else 10, False),
                    ("4128", 20, back == 2),
                ):
                    if skip:
                        continue
                    for m in range(minutes):
                        conn.execute(
                            "INSERT INTO cow_feature_1min (site_id, ts, cow_id, metric, value,"
                            " coverage, source) VALUES (%s, %s, %s, 'feeding_s', 60, 1, 'sim')",
                            (SITE, day + timedelta(hours=8, minutes=m), cow_id),
                        )
            for view in ("cow_feature_1h", "cow_feature_1d"):  # needs autocommit
                conn.execute(f"CALL refresh_continuous_aggregate('{view}', NULL, NULL)")
            _alert(conn, "4127", "possible_heat", "urgent", 8.0)
            _alert(conn, "4128", "possible_illness", "watch", 3.0)
            conn.execute(
                "INSERT INTO alert (site_id, cow_id, type, severity, score, title_key, evidence,"
                " rule_version, dedup_key, source) VALUES (%s, NULL, 'system', 'urgent', 9,"
                " 'alert.system', '[]', 'r1', 'camera-down', 'sim')",
                (SITE,),
            )
        yield url


def _client(db_url: str, tmp_path_factory, login: str | None) -> TestClient:
    settings = Settings(
        SITE,
        db_url,
        tmp_path_factory.mktemp("docs"),
        "x" * 32,
        agent_tokens={HERD_TOKEN: "herd_insights", RECORDS_TOKEN: "records"},
    )
    c = TestClient(create_app(settings))
    if login:
        resp = c.post("/api/v1/auth/login", json={"username": login, "password": PASSWORD})
        assert resp.status_code == 200, resp.text
        c.headers["Authorization"] = f"Bearer {resp.json()['token']}"
    return c


@pytest.fixture(scope="module")
def staff(db_url, tmp_path_factory) -> TestClient:
    return _client(db_url, tmp_path_factory, "staff1")


@pytest.fixture(scope="module")
def admin(db_url, tmp_path_factory) -> TestClient:
    return _client(db_url, tmp_path_factory, "admin1")


@pytest.fixture(scope="module")
def agent(db_url, tmp_path_factory) -> TestClient:
    return _client(db_url, tmp_path_factory, None)


# ---------------------------------------------------------------- overview


def test_overview_counts_cow_alerts_only(staff):
    resp = staff.get("/api/v1/herd/overview")
    assert resp.status_code == 200, resp.text
    overview = HerdOverview.model_validate(resp.json())
    assert overview.open_alerts.model_dump() == {"watch": 1, "warn": 0, "urgent": 1}


# ---------------------------------------------------------------- series


def test_cow_series_has_a_personal_band_and_no_zero_for_gaps(staff):
    start = (TODAY - timedelta(days=4)).isoformat()
    resp = staff.get(
        "/api/v1/cows/4128/series", params={"metric": "feeding_min", "bucket": "1d", "from": start}
    )
    assert resp.status_code == 200, resp.text
    series = Series.model_validate(resp.json())
    assert series.unit == "min"
    # Daily buckets start at site-local midnight (Africa/Algiers), so key them by local day.
    days = {p.ts.astimezone(SITE_TZ).date(): p for p in series.points}
    assert (TODAY - timedelta(days=2)).date() not in days  # the missing day is absent
    point = days[(TODAY - timedelta(days=1)).date()]
    assert point.value == pytest.approx(20.0)
    assert point.baseline_low == pytest.approx(20.0)


def test_cow_series_value_below_its_own_band(staff):
    start = (TODAY - timedelta(days=2)).isoformat()
    resp = staff.get(
        "/api/v1/cows/4127/series", params={"metric": "feeding_min", "bucket": "1d", "from": start}
    )
    last = Series.model_validate(resp.json()).points[-1]
    assert last.value == pytest.approx(2.0)
    assert last.value < last.baseline_low


def test_herd_series_is_the_median_of_the_cows(staff):
    start = (TODAY - timedelta(days=5)).isoformat()
    resp = staff.get(
        "/api/v1/herd/series", params={"metric": "feeding_min", "bucket": "1d", "from": start}
    )
    assert resp.status_code == 200, resp.text
    first = Series.model_validate(resp.json()).points[0]
    assert first.value == pytest.approx(15.0)  # median of 10 and 20


def test_series_rejects_bad_windows_and_unknown_cows(staff):
    assert staff.get("/api/v1/cows/9999/series", params={"metric": "steps"}).status_code == 404
    bad = staff.get(
        "/api/v1/herd/series",
        params={
            "metric": "steps",
            "from": TODAY.isoformat(),
            "to": (TODAY - timedelta(1)).isoformat(),
        },
    )
    assert (bad.status_code, bad.json()["key"]) == (422, "error.series.bad_window")


# ---------------------------------------------------------------- proposals


def test_staff_cannot_decide_but_can_read(staff, db_url):
    with psycopg.connect(db_url, autocommit=True) as conn:
        pid = _proposal(conn, "model_action", {"action": "promote"}, agent="model_ops")
    listed = staff.get("/api/v1/proposals", params={"status": "proposed"})
    assert listed.status_code == 200, listed.text
    assert pid in [Proposal.model_validate(p).id for p in listed.json()]
    resp = staff.post(f"/api/v1/proposals/{pid}/approve", json={})
    assert (resp.status_code, resp.json()["key"]) == (403, "error.proposal.forbidden")
    assert staff.get(f"/api/v1/proposals/{pid}").json()["status"] == "proposed"


def test_admin_approves_once_and_a_second_decision_conflicts(admin, db_url):
    with psycopg.connect(db_url, autocommit=True) as conn:
        pid = _proposal(conn, "model_action", {"action": "promote"}, agent="model_ops")
    resp = admin.post(f"/api/v1/proposals/{pid}/approve", json={"comment": "looks right"})
    assert resp.status_code == 200, resp.text
    done = Proposal.model_validate(resp.json())
    assert (done.status.value, done.decided_by is not None) == ("approved", True)
    again = admin.post(f"/api/v1/proposals/{pid}/reject", json={})
    assert (again.status_code, again.json()["key"]) == (409, "error.proposal.not_pending")
    assert admin.post("/api/v1/proposals/999999/approve", json={}).status_code == 404


def test_reject_records_the_decision(admin, db_url):
    with psycopg.connect(db_url, autocommit=True) as conn:
        pid = _proposal(conn, "model_action", {"action": "disable"}, agent="model_ops")
        before = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    resp = admin.post(f"/api/v1/proposals/{pid}/reject", json={"comment": "not now"})
    assert resp.json()["status"] == "rejected"
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == before + 1


def test_approved_record_draft_is_written_to_the_record(admin, db_url):
    payload = {
        "cow_id": "4127",
        "event_type": "treatment",
        "fields": {"drug": "sim-drug"},
        "event_date": "2026-11-20",
        "evidence": [{"type": "note", "id": "1"}],
    }
    with psycopg.connect(db_url, autocommit=True) as conn:
        pid = _proposal(conn, "record_draft", payload)
    resp = admin.post(f"/api/v1/proposals/{pid}/approve", json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "applied"
    assert resp.json()["applied_at"] is not None
    events = admin.get("/api/v1/cows/4127/events", params={"kind": "treatment"}).json()
    assert [e["details"] for e in events] == [{"drug": "sim-drug"}]
    assert events[0]["entry_source"] == "agent_confirmed"


def test_a_draft_that_cannot_be_applied_fails_and_writes_nothing(admin, db_url):
    payload = {"cow_id": "9999", "event_type": "treatment", "fields": {}, "evidence": []}
    with psycopg.connect(db_url, autocommit=True) as conn:
        pid = _proposal(conn, "record_draft", payload)
    resp = admin.post(f"/api/v1/proposals/{pid}/approve", json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "failed"
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert (
            conn.execute("SELECT count(*) FROM health_event WHERE cow_id = '9999'").fetchone()[0]
            == 0
        )


# ---------------------------------------------------------------- agent tools


def _tool(agent, path, token=HERD_TOKEN, **params):
    return agent.get(f"/api/v1/agent-tools/{path}", params=params, headers={"X-Agent-Token": token})


def test_attention_list_tool_is_ranked_and_cites_alerts(agent):
    resp = _tool(agent, "attention_list")
    assert resp.status_code == 200, resp.text
    items = AttentionListResult.model_validate(resp.json()).items
    assert [i.cow_id for i in items] == ["4127", "4128"]  # system alert has no cow
    assert items[0].source.type.value == "alert"


def test_cow_summary_tool(agent):
    resp = _tool(agent, "cow_summary", cow_id="4127")
    assert resp.status_code == 200, resp.text
    assert CowSummaryResult.model_validate(resp.json()).cow_id == "4127"
    assert _tool(agent, "cow_summary", cow_id="9999").status_code == 404


def test_herd_stats_finds_cows_below_their_own_baseline(agent):
    resp = _tool(agent, "herd_stats", metric="feeding_min", days=7, below_baseline_days=1)
    assert resp.status_code == 200, resp.text
    cows = HerdStatsResult.model_validate(resp.json()).cows
    assert [c.cow_id for c in cows] == ["4127"]  # fed 2 minutes yesterday against its usual 10


def test_find_cow_by_number_name_and_tag(agent):
    for query, matched in (("4127", "farm_number"), ("zahra", "name"), ("E200-0001", "tag")):
        resp = _tool(agent, "find_cow", query=query)
        assert resp.status_code == 200, resp.text
        match = FindCowResult.model_validate(resp.json()).matches[0]
        assert match.matched_on.value == matched


def test_cow_notes_tool_serves_only_agent_visible_notes(agent, staff):
    for body, visible in (("hoof looks sore", True), ("private remark", False)):
        resp = staff.post(
            "/api/v1/cows/4128/notes",
            json={"body": body, "category": "health", "agent_visible": visible},
        )
        assert resp.status_code == 201, resp.text
    resp = _tool(agent, "cow_notes", cow_id="4128")
    notes = CowNotesResult.model_validate(resp.json()).notes
    assert [n.body for n in notes] == ["hoof looks sore"]
    assert notes[0].source.type.value == "note"


def test_create_draft_event_makes_a_proposal_and_changes_no_record(agent, admin):
    body = {
        "cow_id": "4128",
        "event_type": "heat_observed",
        "fields": {"intensity": "high"},
        "evidence": [{"type": "alert", "id": "1"}],
    }
    resp = agent.post(
        "/api/v1/agent-tools/create_draft_event",
        json=body,
        headers={"X-Agent-Token": RECORDS_TOKEN},
    )
    assert resp.status_code == 201, resp.text
    draft = CreateDraftEventResult.model_validate(resp.json())
    proposal = admin.get(f"/api/v1/proposals/{draft.draft_id}").json()
    assert (proposal["kind"], proposal["status"]) == ("record_draft", "proposed")
    assert proposal["created_by_agent"] == "records"
    assert admin.get("/api/v1/cows/4128/events", params={"kind": "heat_observed"}).json() == []


# ---------------------------------------------------------------- reference library

GUIDE = (
    b"Lameness in dairy cows. A cow that is lame lies down more and walks less. Check the hooves"
    b" for stones and swelling. If she does not improve in a day, or will not put weight on a"
    b" leg, call a veterinarian."
)


def _chunk(db_url: str, document_id: int, text: str, index: int = 0) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO doc_chunk (site_id, source_type, source_id, chunk_index, text, language)"
            " VALUES (%s, 'document', %s, %s, %s, 'en')",
            (SITE, document_id, index, text),
        )


def test_only_an_admin_adds_to_the_library_and_staff_can_read_it(staff, admin):
    files = {"file": ("lameness-guide.txt", GUIDE, "text/plain")}
    denied = staff.post("/api/v1/reference-documents", files=files)
    assert (denied.status_code, denied.json()["key"]) == (403, "error.reference.forbidden")

    resp = admin.post("/api/v1/reference-documents", files=files, data={"language": "en"})
    assert resp.status_code == 201, resp.text
    doc = ReferenceDocument.model_validate(resp.json())
    assert doc.filename == "lameness-guide.txt" and doc.extraction_status.value == "pending"

    assert [d["id"] for d in staff.get("/api/v1/reference-documents").json()] == [doc.id]
    # (each test client has its own document folder, so the file is read as its uploader)
    assert admin.get(f"/api/v1/documents/{doc.id}/content").content == GUIDE
    # it is not a cow document: the cow-document endpoints do not know it
    assert staff.get(f"/api/v1/documents/{doc.id}").status_code == 404
    assert staff.patch(f"/api/v1/documents/{doc.id}", json={"language": "ar"}).status_code == 404
    bad = admin.post(
        "/api/v1/reference-documents", files={"file": ("x.pdf", b"MZ\x90\x00", "application/pdf")}
    )
    assert bad.status_code == 415

    assert staff.delete(f"/api/v1/documents/{doc.id}").status_code == 403
    assert admin.delete(f"/api/v1/documents/{doc.id}").status_code == 204
    assert staff.get("/api/v1/reference-documents").json() == []


def test_reference_search_returns_cited_whole_chunks_to_herd_insights_only(agent, admin, db_url):
    doc = admin.post(
        "/api/v1/reference-documents",
        files={"file": ("care-guide.txt", GUIDE, "text/plain")},
    ).json()
    long_text = GUIDE.decode() + " " + "More advice on resting the cow. " * 20
    _chunk(db_url, doc["id"], long_text)
    resp = _tool(agent, "search_reference_documents", query="hooves or lameness", limit=3)
    assert resp.status_code == 200, resp.text
    hits = SearchReferenceDocumentsResult.model_validate(resp.json()).hits
    assert len(hits) == 1
    hit = hits[0]
    assert hit.document_id == str(doc["id"]) and hit.filename == "care-guide.txt"
    assert hit.excerpt == long_text  # the whole chunk, not a cut
    assert (hit.source.type.value, hit.source.id, hit.source.chunk) == (
        "document",
        str(doc["id"]),
        0,
    )

    assert (
        _tool(agent, "search_reference_documents", token=RECORDS_TOKEN, query="hooves").status_code
        == 403
    )
    assert _tool(agent, "search_reference_documents", query="giraffe").json() == {"hits": []}

    # the cow-document search never returns library text
    cow = _tool(agent, "search_cow_documents", cow_id="4127", query="hooves")
    assert cow.json() == {"hits": []}

    # staff can switch a document off for agents; the library view honours it
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE cow_document SET agent_visible = false WHERE id = %s", (doc["id"],))
    assert _tool(agent, "search_reference_documents", query="hooves").json() == {"hits": []}
    assert admin.delete(f"/api/v1/documents/{doc['id']}").status_code == 204
