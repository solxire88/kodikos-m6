"""The queue: claim pending documents with SKIP LOCKED, extract, write doc_chunk rows.

Connections must be autocommit: every step runs in its own short transaction, and the
slow extraction happens outside any transaction. Runs as role `barn_docs_worker`: it reads
`cow_document` and `cow_note`, updates only the `extraction_*` and `checksum_verified_at`
columns, and owns `doc_chunk`.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from barn_docs_worker.chunking import Chunk, chunk_pages
from barn_docs_worker.extract import SUPPORTED, ExtractionError, Page, extract, resolve, sha256_of

log = logging.getLogger("barn_docs_worker")

Conn = psycopg.Connection[Any]

# A document left in `processing` this long (worker crashed) is claimed again.
STALE_CLAIM = timedelta(minutes=15)
NOTE_BATCH = 50

CLAIM = """
UPDATE cow_document
SET extraction_status = 'processing', extraction_started_at = clock_timestamp(),
    extraction_error = NULL
WHERE id = (
    SELECT id FROM cow_document
    WHERE mime_type = ANY(%(types)s)
      AND (extraction_status = 'pending'
           OR (extraction_status = 'processing' AND extraction_started_at < now() - %(stale)s))
    ORDER BY uploaded_at, id
    LIMIT 1
    FOR UPDATE SKIP LOCKED
)
RETURNING id, site_id, mime_type, storage_path, sha256, language, deleted_at,
          extraction_started_at
"""

# Only the worker holding the claim may finish it: a stale claim taken over by another
# worker no longer matches `extraction_started_at`.
FINISH = """
UPDATE cow_document
SET extraction_status = %(status)s, extraction_error = %(error)s,
    checksum_verified_at = CASE WHEN %(verified)s THEN now() ELSE checksum_verified_at END
WHERE id = %(id)s AND extraction_status = 'processing' AND extraction_started_at = %(claimed)s
"""

INSERT_CHUNK = """
INSERT INTO doc_chunk (site_id, source_type, source_id, chunk_index, page, text, language,
                       ocr_confidence)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""

STALE_NOTES = """
SELECT n.id FROM cow_note n
WHERE n.deleted_at IS NULL AND btrim(n.body) <> ''
  AND NOT EXISTS (
      SELECT 1 FROM doc_chunk c
      WHERE c.source_type = 'note' AND c.source_id = n.id
        AND c.created_at >= COALESCE(n.updated_at, n.created_at))
ORDER BY n.id
LIMIT %s
"""


def claim_document(conn: Conn) -> dict[str, Any] | None:
    """Take the oldest pending document, or None. Two workers never get the same one."""
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(CLAIM, {"types": list(SUPPORTED), "stale": STALE_CLAIM})
        return cur.fetchone()


def _replace_chunks(
    conn: Conn, site_id: str, source_type: str, source_id: int, chunks: list[Chunk]
) -> None:
    conn.execute(
        "DELETE FROM doc_chunk WHERE source_type = %s AND source_id = %s",
        (source_type, source_id),
    )
    with conn.cursor() as cur:
        cur.executemany(
            INSERT_CHUNK,
            [
                (
                    site_id,
                    source_type,
                    source_id,
                    c.index,
                    c.page,
                    c.text,
                    c.language,
                    c.ocr_confidence,
                )
                for c in chunks
            ],
        )


def _finish(
    conn: Conn,
    doc: dict[str, Any],
    status: str,
    error: str | None = None,
    chunks: list[Chunk] | None = None,
    verified: bool = False,
) -> bool:
    with conn.transaction():
        cur = conn.execute(
            FINISH,
            {
                "status": status,
                "error": error,
                "verified": verified,
                "id": doc["id"],
                "claimed": doc["extraction_started_at"],
            },
        )
        if cur.rowcount != 1:
            log.warning("document %s: claim lost to another worker, result dropped", doc["id"])
            return False
        if chunks is not None:
            _replace_chunks(conn, doc["site_id"], "document", doc["id"], chunks)
    return True


def _read(doc: dict[str, Any], store: Path) -> list[Page]:
    path = resolve(store, doc["storage_path"])
    if path is None:
        raise ExtractionError("extraction.file_missing")
    if sha256_of(path) != doc["sha256"]:
        raise ExtractionError("extraction.checksum_mismatch")
    return extract(path, doc["mime_type"])


def process_document(conn: Conn, doc: dict[str, Any], store: Path) -> str:
    """Extract one claimed document and record the outcome.

    Returns the status written, or "lost" when another worker took the claim over meanwhile.
    """
    if doc["deleted_at"] is not None:
        return "skipped" if _finish(conn, doc, "skipped", "extraction.deleted") else "lost"
    try:
        pages = _read(doc, store)
    except ExtractionError as err:
        # A scan with no text layer is not an error: OCR (later) picks it up.
        status = "skipped" if err.key == "extraction.needs_ocr" else "failed"
        log.info("document %s: %s (%s)", doc["id"], status, err.key)
        return status if _finish(conn, doc, status, err.key) else "lost"
    except Exception:
        log.exception("document %s: unexpected extraction error", doc["id"])
        return "failed" if _finish(conn, doc, "failed", "extraction.internal") else "lost"
    chunks = chunk_pages(pages, doc["language"])
    if not _finish(conn, doc, "done", chunks=chunks, verified=True):  # hash just checked
        return "lost"
    log.info("document %s: done, %d chunks", doc["id"], len(chunks))
    return "done"


def chunk_note(conn: Conn, note_id: int) -> bool:
    """(Re)chunk one note if still stale. An advisory lock keeps two workers apart."""
    with conn.transaction():
        key = f"doc_chunk:note:{note_id}"
        locked = conn.execute(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (key,)
        ).fetchone()
        if not locked or not locked[0]:
            return False
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT n.id, n.site_id, n.body, n.language FROM cow_note n
                WHERE n.id = %s AND n.deleted_at IS NULL AND NOT EXISTS (
                    SELECT 1 FROM doc_chunk c
                    WHERE c.source_type = 'note' AND c.source_id = n.id
                      AND c.created_at >= COALESCE(n.updated_at, n.created_at))
                """,
                (note_id,),
            )
            note = cur.fetchone()
        if note is None:
            return False
        chunks = chunk_pages([Page(None, note["body"].strip())], note["language"])
        _replace_chunks(conn, note["site_id"], "note", note["id"], chunks)
    return True


def chunk_notes(conn: Conn, batch: int = NOTE_BATCH) -> int:
    """Chunk new and edited notes so search covers notes and documents alike."""
    done = 0
    while True:
        with conn.transaction():
            ids = [r[0] for r in conn.execute(STALE_NOTES, (batch,)).fetchall()]
        progressed = sum(chunk_note(conn, i) for i in ids)
        done += progressed
        if len(ids) < batch or progressed == 0:
            return done


def drain(conn: Conn, store: Path) -> int:
    """Process every claimable document, then every stale note. Returns documents handled."""
    handled = 0
    while (doc := claim_document(conn)) is not None:
        process_document(conn, doc, store)
        handled += 1
    chunk_notes(conn)
    return handled
