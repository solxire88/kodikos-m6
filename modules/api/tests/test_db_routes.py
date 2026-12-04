"""End-to-end route tests against a throwaway migrated database.

Skipped unless TEST_DATABASE_URL is set (see barn_testkit.db). Every response is
checked against the generated contract models.
"""

from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from barn_api.app import create_app
from barn_api.security import hash_password
from barn_api.settings import Settings
from barn_contracts.http_models import (
    Cow,
    CowListItem,
    CowTag,
    Document,
    ImportReport,
    Note,
    NoteRevision,
    RecordEvent,
    Session,
    TimelineEntry,
)
from barn_testkit.db import migrated_database, require_test_db

PASSWORD = "sim-password-123"


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES ('site-test', 'Test barn')")
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES ('site-test', 'staff1', %s, 'staff')",
                (hash_password(PASSWORD),),
            )
        yield url


@pytest.fixture(scope="module")
def client(db_url: str, tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    settings = Settings(
        site_id="site-test",
        database_url=db_url,
        document_store=tmp_path_factory.mktemp("docs"),
        session_secret="x" * 32,
    )
    c = TestClient(create_app(settings))
    resp = c.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    session = Session.model_validate(resp.json())
    c.headers["Authorization"] = f"Bearer {session.token}"
    return c


def test_wrong_password(db_url: str, tmp_path: Path):
    settings = Settings("site-test", db_url, tmp_path, "x" * 32)
    resp = TestClient(create_app(settings)).post(
        "/api/v1/auth/login", json={"username": "staff1", "password": "nope"}
    )
    assert resp.status_code == 401
    assert resp.json()["key"] == "error.auth.invalid_credentials"


def test_validation_error_is_a_problem(client: TestClient):
    resp = client.post("/api/v1/auth/login", json={})
    assert resp.status_code == 422
    assert resp.json()["key"] == "error.validation"
    assert "body.username" in resp.json()["params"]["fields"]


def test_me_and_language_preference(client: TestClient):
    assert client.get("/api/v1/auth/me").json()["locale"] == "ar"
    resp = client.patch("/api/v1/auth/me", json={"locale": "en"})
    assert resp.json()["locale"] == "en"


def test_cow_lifecycle(client: TestClient):
    resp = client.post(
        "/api/v1/cows",
        json={"farm_number": "4127", "status": "lactating", "name": "Daisy", "group": "A"},
    )
    assert resp.status_code == 201, resp.text
    Cow.model_validate(resp.json())
    assert (
        client.post("/api/v1/cows", json={"farm_number": "4127", "status": "dry"}).status_code
        == 409
    )

    tag = client.post("/api/v1/cows/4127/tags", json={"tag_id": "E2001", "tag_type": "uhf_epc"})
    assert tag.status_code == 201, tag.text
    CowTag.model_validate(tag.json())
    client.post("/api/v1/cows/4127/tags", json={"tag_id": "E2002", "tag_type": "uhf_epc"})
    tags = client.get("/api/v1/cows/4127/tags").json()
    assert [t["valid_to"] is None for t in tags] == [True, False]  # old tag closed

    page = client.get("/api/v1/cows", params={"q": "E2002"}).json()
    assert [CowListItem.model_validate(i).active_tag for i in page["items"]] == ["E2002"]

    ev = client.post(
        "/api/v1/cows/4127/events", json={"kind": "calving", "event_date": "2026-10-01"}
    )
    assert ev.status_code == 201, ev.text
    RecordEvent.model_validate(ev.json())
    cow = Cow.model_validate(client.get("/api/v1/cows/4127").json())
    assert cow.parity == 1 and cow.repro_status.value == "open"

    status = client.post(
        "/api/v1/cows/4127/events",
        json={"kind": "status_change", "event_date": "2026-11-01", "details": {"status": "dry"}},
    )
    assert status.status_code == 201, status.text
    assert client.get("/api/v1/cows/4127").json()["status"] == "dry"

    assert client.get("/api/v1/cows/9999").json()["key"] == "error.cow.not_found"


def test_notes_with_revisions(client: TestClient):
    client.post("/api/v1/cows", json={"farm_number": "5001", "status": "lactating"})
    resp = client.post(
        "/api/v1/cows/5001/notes",
        json={"body": "عرج خفيف في الرجل الخلفية", "category": "health", "language": "ar"},
    )
    assert resp.status_code == 201, resp.text
    note = Note.model_validate(resp.json())

    edited = client.patch(f"/api/v1/notes/{note.id}", json={"body": "edited", "pinned": True})
    assert edited.json()["body"] == "edited"
    revs = client.get(f"/api/v1/notes/{note.id}/revisions").json()
    assert [NoteRevision.model_validate(r).previous_body for r in revs] == [
        "عرج خفيف في الرجل الخلفية"
    ]

    assert client.delete(f"/api/v1/notes/{note.id}").status_code == 204
    assert client.get("/api/v1/cows/5001/notes").json() == []
    assert client.patch(f"/api/v1/notes/{note.id}", json={"pinned": False}).status_code == 404


def test_documents_upload_download_delete(client: TestClient):
    client.post("/api/v1/cows", json={"farm_number": "6001", "status": "dry"})
    pdf = b"%PDF-1.7\nsimulated vet report\n"
    resp = client.post(
        "/api/v1/cows/6001/documents",
        files={"file": ("../vet report.pdf", pdf, "image/png")},  # declared type is ignored
        data={"category": "vet_report", "language": "fr"},
    )
    assert resp.status_code == 201, resp.text
    doc = Document.model_validate(resp.json())
    assert doc.mime_type.value == "application/pdf"
    assert doc.filename == "vet report.pdf"

    content = client.get(f"/api/v1/documents/{doc.id}/content")
    assert content.status_code == 200
    assert content.content == pdf
    assert content.headers["x-content-type-options"] == "nosniff"

    exe = client.post(
        "/api/v1/cows/6001/documents",
        files={"file": ("x.pdf", b"MZ\x90\x00", "application/pdf")},
        data={"category": "other"},
    )
    assert exe.status_code == 415

    timeline = client.get("/api/v1/cows/6001/timeline").json()
    assert [TimelineEntry.model_validate(t).kind.value for t in timeline] == ["document"]

    assert client.delete(f"/api/v1/documents/{doc.id}").status_code == 204
    assert client.get(f"/api/v1/documents/{doc.id}/content").status_code == 404


def test_csv_import_dry_run_then_commit(client: TestClient):
    csv_text = "farm_number,status,name\n7001,lactating,Amel\n7002,heifer,\n"
    headers = {"Content-Type": "text/csv"}
    dry = client.post(
        "/api/v1/imports/records",
        params={"kind": "cows"},
        content=csv_text.encode(),
        headers=headers,
    )
    report = ImportReport.model_validate(dry.json())
    assert (report.dry_run, report.rows_total, report.rows_ok, report.errors) == (True, 2, 2, [])
    assert client.get("/api/v1/cows/7001").status_code == 404  # nothing written

    real = client.post(
        "/api/v1/imports/records",
        params={"kind": "cows", "dry_run": "false"},
        content=csv_text.encode(),
        headers=headers,
    )
    assert real.json()["errors"] == []
    assert client.get("/api/v1/cows/7001").status_code == 200

    again = client.post(
        "/api/v1/imports/records",
        params={"kind": "cows", "dry_run": "false"},
        content=csv_text.encode(),
        headers=headers,
    ).json()
    assert {e["message"]["key"] for e in again["errors"]} == {"error.import.cow_exists"}

    repro = (
        "farm_number,kind,event_date,sire\n"
        "7001,insemination,2026-11-20,HOL-1\n"
        "404,calving,2026-01-01,\n"
    )
    rep = client.post(
        "/api/v1/imports/records",
        params={"kind": "repro", "dry_run": "false"},
        content=repro.encode(),
        headers=headers,
    ).json()
    assert rep["rows_ok"] == 1
    assert rep["errors"][0]["message"]["key"] == "error.import.cow_not_found"
    # one failed row means nothing is committed
    assert client.get("/api/v1/cows/7001/events").json() == []
