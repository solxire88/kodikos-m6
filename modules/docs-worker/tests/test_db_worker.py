"""Queue tests against a migrated database, as role barn_docs_worker (proves the grants).

Needs TEST_DATABASE_URL (admin URL); skipped otherwise.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from barn_docs_worker.extract import pdftotext_bin
from barn_docs_worker.worker import (
    CLAIM,
    STALE_CLAIM,
    SUPPORTED,
    chunk_notes,
    claim_document,
    drain,
    process_document,
)
from barn_testkit.db import migrated_database, require_test_db

FIXTURES = Path(__file__).parent.parent / "fixtures"
SITE, COW = "site-test", "C0412"
needs_pdftotext = pytest.mark.skipif(pdftotext_bin() is None, reason="pdftotext not installed")


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    with migrated_database(require_test_db()) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Test barn')", (SITE,))
            conn.execute(
                "INSERT INTO cow (site_id, cow_id, farm_number, status)"
                " VALUES (%s, %s, '0412', 'lactating')",
                (SITE, COW),
            )
        yield url


@pytest.fixture
def admin(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DELETE FROM doc_chunk")
        conn.execute("DELETE FROM cow_note")
        conn.execute("UPDATE cow SET photo_document_id = NULL")
        conn.execute("DELETE FROM cow_document")
        yield conn


def _worker_conn(db_url: str) -> psycopg.Connection:
    conn = psycopg.connect(db_url, autocommit=True)
    conn.execute("SET ROLE barn_docs_worker")
    return conn


@pytest.fixture
def worker(db_url: str) -> Iterator[psycopg.Connection]:
    with _worker_conn(db_url) as conn:
        yield conn


@pytest.fixture
def store(tmp_path: Path) -> Path:
    return tmp_path


def add_document(
    admin: psycopg.Connection,
    store: Path,
    data: bytes,
    mime: str,
    *,
    sha: str | None = None,
    write: bool = True,
    language: str | None = None,
) -> int:
    digest = hashlib.sha256(data).hexdigest()
    rel = f"{digest[:2]}/{digest}"
    if write:
        (store / digest[:2]).mkdir(exist_ok=True)
        (store / rel).write_bytes(data)
    row = admin.execute(
        """
        INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes, sha256,
                                  storage_path, category, language)
        VALUES (%s, %s, 'sim', %s, %s, %s, %s, 'vet_report', %s) RETURNING id
        """,
        (SITE, COW, mime, len(data), sha or digest, rel, language),
    ).fetchone()
    assert row
    return row[0]


def status(admin: psycopg.Connection, doc_id: int) -> tuple:
    row = admin.execute(
        "SELECT extraction_status, extraction_error, checksum_verified_at IS NOT NULL"
        " FROM cow_document WHERE id = %s",
        (doc_id,),
    ).fetchone()
    assert row
    return tuple(row)


def chunks(admin: psycopg.Connection, source_type: str, source_id: int) -> list[tuple]:
    return admin.execute(
        "SELECT chunk_index, page, language, text FROM doc_chunk"
        " WHERE source_type = %s AND source_id = %s ORDER BY chunk_index",
        (source_type, source_id),
    ).fetchall()


@needs_pdftotext
def test_text_pdf_is_chunked_with_pages(admin, worker, store):
    doc = add_document(
        admin, store, (FIXTURES / "vet_report_sim.pdf").read_bytes(), "application/pdf"
    )
    assert drain(worker, store) == 1
    assert status(admin, doc) == ("done", None, True)
    rows = chunks(admin, "document", doc)
    assert [(i, p, lang) for i, p, lang, _ in rows] == [(0, 1, "en"), (1, 2, "en")]
    assert "ketosis" in rows[0][3]
    visible = admin.execute(
        "SELECT count(*) FROM agent_v_doc_chunk WHERE source_id = %s AND cow_id = %s", (doc, COW)
    ).fetchone()
    assert visible == (2,)


def test_arabic_text_file(admin, worker, store):
    data = (FIXTURES / "lab_result_ar_sim.txt").read_bytes()
    doc = add_document(admin, store, data, "text/plain")
    drain(worker, store)
    assert status(admin, doc)[0] == "done"
    rows = chunks(admin, "document", doc)
    assert rows[0][1] is None and rows[0][2] == "ar"


def test_failures_record_a_key_and_do_not_block_the_queue(admin, worker, store):
    missing = add_document(admin, store, b"gone", "text/plain", write=False)
    tampered = add_document(admin, store, b"original", "text/plain", sha="0" * 64)
    good = add_document(admin, store, b"Milk recovered.", "text/plain")
    assert drain(worker, store) == 3
    assert status(admin, missing) == ("failed", "extraction.file_missing", False)
    assert status(admin, tampered) == ("failed", "extraction.checksum_mismatch", False)
    assert status(admin, good)[0] == "done"


@needs_pdftotext
def test_scan_without_text_waits_when_ocr_is_off(admin, worker, store, monkeypatch):
    monkeypatch.setenv("OCR", "off")
    doc = add_document(
        admin, store, (FIXTURES / "blank_scan_sim.pdf").read_bytes(), "application/pdf"
    )
    drain(worker, store)
    assert status(admin, doc)[:2] == ("skipped", "extraction.needs_ocr")
    assert chunks(admin, "document", doc) == []


def test_images_wait_when_ocr_is_off_and_deleted_documents_are_skipped(
    admin, worker, store, monkeypatch
):
    monkeypatch.setenv("OCR", "off")
    image = add_document(admin, store, b"\x89PNG sim", "image/png")
    deleted = add_document(admin, store, b"old note", "text/plain")
    admin.execute("UPDATE cow_document SET deleted_at = now() WHERE id = %s", (deleted,))
    assert drain(worker, store) == 2
    assert status(admin, image)[:2] == ("skipped", "extraction.needs_ocr")
    assert status(admin, deleted)[:2] == ("skipped", "extraction.deleted")


def test_two_workers_never_claim_the_same_document(admin, worker, store, db_url):
    first = add_document(admin, store, b"one", "text/plain")
    second = add_document(admin, store, b"two", "text/plain")
    with _worker_conn(db_url) as other, other.transaction():
        held = other.execute(CLAIM, {"types": list(SUPPORTED), "stale": STALE_CLAIM}).fetchone()
        assert held and held[0] == first  # row lock held until this transaction ends
        got = claim_document(worker)
        assert got and got["id"] == second
        assert claim_document(worker) is None


def test_stale_claims_are_taken_over_and_the_old_result_is_dropped(admin, worker, store):
    doc = add_document(admin, store, b"Rumen fill low.", "text/plain")
    old = claim_document(worker)
    assert old and old["id"] == doc
    assert claim_document(worker) is None  # a fresh claim is respected
    admin.execute(
        "UPDATE cow_document SET extraction_started_at = now() - interval '1 hour' WHERE id = %s",
        (doc,),
    )
    new = claim_document(worker)
    assert new and new["id"] == doc
    assert process_document(worker, old, store) == "lost"
    assert chunks(admin, "document", doc) == []
    assert process_document(worker, new, store) == "done"
    assert len(chunks(admin, "document", doc)) == 1


def test_extracting_again_replaces_chunks(admin, worker, store):
    doc = add_document(admin, store, b"First pass.", "text/plain")
    drain(worker, store)
    admin.execute("UPDATE cow_document SET extraction_status = 'pending' WHERE id = %s", (doc,))
    drain(worker, store)
    assert [r[0] for r in chunks(admin, "document", doc)] == [0]


def test_notes_are_chunked_and_rechunked_after_an_edit(admin, worker, store):
    note = admin.execute(
        "INSERT INTO cow_note (site_id, cow_id, body, language, category)"
        " VALUES (%s, %s, 'Limping on the left hind leg.', 'en', 'health') RETURNING id",
        (SITE, COW),
    ).fetchone()[0]
    assert chunk_notes(worker) == 1
    assert chunks(admin, "note", note)[0][3] == "Limping on the left hind leg."
    assert chunk_notes(worker) == 0  # up to date
    admin.execute(
        "UPDATE cow_note SET body = 'تعرج في الرجل الخلفية اليسرى', language = 'ar',"
        " updated_at = now() WHERE id = %s",
        (note,),
    )
    assert chunk_notes(worker) == 1
    rows = chunks(admin, "note", note)
    assert len(rows) == 1 and rows[0][2] == "ar"


def test_new_document_sends_notify(admin, worker, store):
    worker.execute("LISTEN document_pending")
    doc = add_document(admin, store, b"ping", "text/plain")
    got = [n.payload for n in worker.notifies(timeout=5, stop_after=1)]
    assert got == [str(doc)]
