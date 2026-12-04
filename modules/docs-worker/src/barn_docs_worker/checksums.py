"""Weekly integrity check: a stored file whose SHA-256 no longer matches is flagged.

The worker role may update only the `extraction_*` columns and `checksum_verified_at`, so a
mismatch or a missing file sets `extraction_status = 'failed'` with a message key; a match
stamps `checksum_verified_at`. Documents being extracted right now are left alone.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from barn_docs_worker.extract import resolve, sha256_of

log = logging.getLogger("barn_docs_worker")

Conn = psycopg.Connection[Any]

CHECK_EVERY = timedelta(days=7)
BATCH = 200

DUE = """
SELECT id, storage_path, sha256 FROM cow_document
WHERE deleted_at IS NULL AND extraction_status <> 'processing'
  AND (checksum_verified_at IS NULL OR checksum_verified_at < now() - %(every)s)
ORDER BY checksum_verified_at NULLS FIRST, id
LIMIT %(batch)s
"""
OK = "UPDATE cow_document SET checksum_verified_at = now() WHERE id = %s"
FLAG = (
    "UPDATE cow_document SET extraction_status = 'failed', extraction_error = %s"
    " WHERE id = %s AND extraction_status <> 'processing'"
)


def verify_checksums(
    conn: Conn, store: Path, *, every: timedelta = CHECK_EVERY, batch: int = BATCH
) -> Counter[str]:
    """Check documents not verified within `every`. Returns counts: ok, mismatch, missing."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(DUE, {"every": every, "batch": batch})
        due = cur.fetchall()
    result: Counter[str] = Counter()
    for doc in due:
        path = resolve(store, doc["storage_path"])
        if path is None:
            conn.execute(FLAG, ("extraction.file_missing", doc["id"]))
            result["missing"] += 1
            log.error("document %s: file missing from the store", doc["id"])
        elif sha256_of(path) != doc["sha256"]:
            conn.execute(FLAG, ("extraction.checksum_mismatch", doc["id"]))
            result["mismatch"] += 1
            log.error("document %s: checksum no longer matches", doc["id"])
        else:
            conn.execute(OK, (doc["id"],))
            result["ok"] += 1
    return result
