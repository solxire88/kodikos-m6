"""Run log against a migrated database, as role barn_agent_ro (proves the grants).

Needs TEST_DATABASE_URL (admin URL); skipped otherwise.
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
import pytest

from barn_agents.insights import AGENT, explain_alert, make_briefing
from barn_agents.runlog import PgRunLog
from barn_agents.testing import FakeLLM, load_scenario, stub_client
from barn_agents.tools import ToolClient, ToolError
from barn_testkit.db import migrated_database, require_test_db

SITE = "site-test"


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    with migrated_database(require_test_db()) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Test barn')", (SITE,))
        yield url


@pytest.fixture
def admin(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DELETE FROM briefing")
        conn.execute("DELETE FROM agent_citation")
        conn.execute("DELETE FROM agent_run")
        yield conn


@pytest.fixture
def agent_conn(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("SET ROLE barn_agent_ro")
        yield conn


def tools(name: str = "lameness_4127") -> tuple[str, ToolClient]:
    scenario = load_scenario(name)
    return scenario["alert_id"], ToolClient(AGENT, {"api": stub_client(scenario["tools"])})


def test_explanation_run_and_citations_are_written(admin, agent_conn):
    alert_id, client = tools()
    text = "Cow 4127 spent 612 minutes lying down [S2]. A staff note says so [S5]."
    result = explain_alert(alert_id, "en", client, FakeLLM(text), PgRunLog(agent_conn, SITE))

    run = admin.execute(
        "SELECT agent, trigger, locale, llm_model, status, output, tool_calls, finished_at"
        " FROM agent_run"
    ).fetchall()
    assert len(run) == 1
    agent, trigger, locale, model, status, output, calls, finished = run[0]
    assert (agent, trigger, locale, model, status) == (
        "herd_insights",
        "user_request",
        "en",
        "fake-llm",
        "ok",
    )
    assert output == result.to_dict() and finished is not None
    assert calls[0]["tool"] == "alert_evidence"
    cited = admin.execute(
        "SELECT source_type, source_id FROM agent_citation ORDER BY id"
    ).fetchall()
    # the reference quote's source is logged too: every retrieval is traceable
    assert cited == [("series", "4127:lying_min:2026-12-03"), ("note", "9"), ("document", "101")]


def test_failed_run_is_logged_without_output(admin, agent_conn):
    broken = ToolClient(AGENT, {"api": stub_client({})})
    with pytest.raises(ToolError):
        explain_alert("77", "ar", broken, None, PgRunLog(agent_conn, SITE))
    row = admin.execute("SELECT status, error, output FROM agent_run").fetchone()
    assert row == ("failed", "tool.unavailable", None)


def test_briefing_row_is_generated_by_template(admin, agent_conn):
    _, client = tools()
    content = make_briefing("ar", client, PgRunLog(agent_conn, SITE))
    row = admin.execute(
        "SELECT b.locale, b.generated_by, b.content, r.agent FROM briefing b"
        " JOIN agent_run r ON r.id = b.run_id"
    ).fetchone()
    assert row == ("ar", "template", content, "herd_insights")


def test_a_bad_row_leaves_nothing_behind(admin, agent_conn):
    log = PgRunLog(agent_conn, SITE)
    alert_id, client = tools()
    result = explain_alert(alert_id, "en", client, None, log)
    assert result.status == "fallback"
    with pytest.raises(psycopg.errors.CheckViolation):
        from barn_agents.runlog import RunRecord

        log.record(
            RunRecord(
                agent="herd_insights",
                trigger="t",
                locale="fr",
                llm_model=None,
                input={},
                citations=[{"type": "note", "id": "1"}],
            )
        )
    assert admin.execute("SELECT count(*) FROM agent_run").fetchone() == (1,)
    assert admin.execute(
        "SELECT count(*) FROM agent_citation WHERE source_id = '1'"
    ).fetchone() == (0,)


def test_the_role_cannot_touch_alerts_or_records(agent_conn):
    for sql in (
        "UPDATE alert SET status = 'resolved'",
        "DELETE FROM cow_note",
        "INSERT INTO cow_note (site_id, cow_id, body, category) VALUES ('s','c','b','other')",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            agent_conn.execute(sql)
