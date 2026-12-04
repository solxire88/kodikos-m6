"""NOTIFY channels from contracts/db/README.md fire with the row id as payload."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db

SHA = "b" * 64

WRITES = {
    "alert_changed": (
        "INSERT INTO alert (site_id, cow_id, type, severity, score, title_key, evidence,"
        " rule_version, dedup_key, source) VALUES ('site-dev', '4102', 'possible_illness',"
        " 'warn', 0.7, 'alert.illness.title', '{}', 'v0', 'notify-test', 'sim') RETURNING id"
    ),
    "proposal_changed": (
        "INSERT INTO agent_proposal (site_id, kind, created_by_agent, payload, summary_key)"
        " VALUES ('site-dev', 'record_draft', 'records', '{}', 'proposal.draft') RETURNING id"
    ),
    "document_pending": (
        "INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes, sha256,"
        f" storage_path, category) VALUES ('site-dev', '4102', 'n.pdf', 'application/pdf', 5,"
        f" '{SHA}', 'n', 'lab_result') RETURNING id"
    ),
}


def _listen(url: str, channel: str, write_sql: str) -> tuple[str, str]:
    import psycopg

    with psycopg.connect(url, autocommit=True) as listener:
        listener.execute(f"LISTEN {channel}")
        with psycopg.connect(url) as writer:
            row_id = writer.execute(write_sql).fetchone()[0]
        got = list(listener.notifies(timeout=5, stop_after=1))
    assert got, f"no NOTIFY on {channel}"
    return str(row_id), got[0].payload


@pytest.mark.parametrize("channel", list(WRITES))
def test_insert_notifies_with_row_id(seeded_db, channel):
    row_id, payload = _listen(seeded_db, channel, WRITES[channel])
    assert payload == row_id


def test_alert_update_notifies(seeded_db):
    import psycopg

    with psycopg.connect(seeded_db) as conn:
        row = conn.execute("SELECT id FROM alert WHERE dedup_key = 'notify-test'").fetchone()
    alert_id = row[0]
    update = f"UPDATE alert SET status = 'acknowledged' WHERE id = {alert_id} RETURNING id"
    row_id, payload = _listen(seeded_db, "alert_changed", update)
    assert payload == row_id == str(alert_id)
