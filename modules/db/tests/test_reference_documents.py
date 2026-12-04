"""Reference library: a document with no cow, kept out of the cow views, visible to its own view."""

from __future__ import annotations

import psycopg
import pytest

INSERT = (
    "INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes, sha256,"
    " storage_path, category)"
    " VALUES ('site-dev', %s, 'guide.txt', 'text/plain', 10, %s, 'ab/x', %s)"
    " RETURNING id"
)
SHA = "a" * 64


@pytest.mark.db
def test_reference_document_has_no_cow_and_only_it(seeded_db):
    with psycopg.connect(seeded_db, autocommit=True) as conn:
        ref = conn.execute(INSERT, (None, SHA, "reference")).fetchone()[0]
        conn.execute(
            "INSERT INTO doc_chunk (site_id, source_type, source_id, chunk_index, text)"
            " VALUES ('site-dev', 'document', %s, 0, 'Lameness: check the hooves.')",
            (ref,),
        )
        try:
            with pytest.raises(psycopg.errors.CheckViolation):  # a reference needs no cow
                conn.execute(INSERT, ("4100", SHA, "reference"))
            with pytest.raises(psycopg.errors.CheckViolation):  # any other category needs a cow
                conn.execute(INSERT, (None, SHA, "vet_report"))

            hits = conn.execute(
                "SELECT document_id, filename FROM agent_v_reference_chunk WHERE tsv @@"
                " plainto_tsquery('simple', 'lameness')"
            ).fetchall()
            assert hits == [(ref, "guide.txt")]
            # the cow views do not show it
            assert conn.execute(
                "SELECT count(*) FROM agent_v_cow_document WHERE document_id = %s", (ref,)
            ).fetchone() == (0,)
            assert conn.execute(
                "SELECT count(*) FROM agent_v_doc_chunk WHERE source_id = %s"
                " AND source_type = 'document'",
                (ref,),
            ).fetchone() == (0,)
            # hidden from agents when staff switch it off
            conn.execute("UPDATE cow_document SET agent_visible = false WHERE id = %s", (ref,))
            assert conn.execute("SELECT count(*) FROM agent_v_reference_chunk").fetchone() == (0,)
        finally:
            conn.execute("DELETE FROM doc_chunk WHERE source_id = %s", (ref,))
            conn.execute("DELETE FROM cow_document WHERE id = %s", (ref,))
