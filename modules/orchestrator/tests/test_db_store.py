"""The Postgres proposal store against a throwaway migrated database.

Skipped unless TEST_DATABASE_URL is set. Simulated data only.
"""

import psycopg
import pytest

from barn_orchestrator.store import PgProposalStore
from barn_testkit.db import migrated_database, require_test_db

SITE = "site-orch"
PARAMS = {
    "action": "promote",
    "model": {"name": "cow-behaviour", "version": "1.1.0"},
    "evidence": [{"type": "comparison", "id": "c1"}],
}


@pytest.fixture
def store():
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Sim barn')", (SITE,))
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES (%s, 'admin1', 'x', 'admin')",
                (SITE,),
            )
        yield PgProposalStore(url, SITE), url


def test_create_approve_and_mark_round_trip(store):
    s, url = store
    pid = s.create(PARAMS, "model_ops")
    assert s.approved() == []  # proposed is not approved
    with psycopg.connect(url, autocommit=True) as conn:  # what the API does
        conn.execute(
            "UPDATE agent_proposal SET status = 'approved', decided_by = 1, decided_at = now()"
            " WHERE id = %s",
            (pid,),
        )
    (row,) = s.approved()
    assert (row.id, row.action, row.model, row.decided_by) == (
        pid,
        "promote",
        ("cow-behaviour", "1.1.0"),
        "1",
    )
    s.mark(pid, "applied")
    assert s.approved() == []
    with psycopg.connect(url, autocommit=True) as conn:
        status, applied_at = conn.execute(
            "SELECT status, applied_at FROM agent_proposal WHERE id = %s", (pid,)
        ).fetchone()
    assert status == "applied" and applied_at is not None


def test_mark_never_touches_a_proposal_nobody_approved(store):
    s, url = store
    pid = s.create(PARAMS, "model_ops")
    s.mark(pid, "applied")
    with psycopg.connect(url, autocommit=True) as conn:
        assert conn.execute(
            "SELECT status FROM agent_proposal WHERE id = %s", (pid,)
        ).fetchone() == ("proposed",)
