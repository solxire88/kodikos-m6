"""Run log: every run and its tool calls land in `agent_run`, citations in `agent_citation`.

Role `barn_agent_ro` may INSERT and UPDATE `agent_run` but cannot SELECT it, and Postgres needs
SELECT for `UPDATE ... WHERE id`. So a run is written once, when it finishes, in one transaction.
Tool calls hold params and source ids only, never note or document text.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

import psycopg
from psycopg.types.json import Jsonb

STATUSES = ("ok", "failed", "postcheck_rejected", "fallback")


@dataclass
class RunRecord:
    agent: str
    trigger: str  # user_request | schedule | system_event
    locale: str | None
    llm_model: str | None
    input: dict[str, Any]
    status: str = "failed"
    output: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    citations: list[dict[str, Any]] = field(default_factory=list)
    briefing: dict[str, Any] | None = None  # content for the `briefing` table
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


class RunLog(Protocol):
    def record(self, run: RunRecord) -> None: ...


class MemoryRunLog:
    def __init__(self) -> None:
        self.runs: list[RunRecord] = []

    def record(self, run: RunRecord) -> None:
        self.runs.append(run)


INSERT_RUN = """
INSERT INTO agent_run (id, site_id, agent, trigger, locale, llm_model, status, input, output,
                       tool_calls, error, started_at, finished_at)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
INSERT_BRIEFING = """
INSERT INTO briefing (site_id, locale, generated_by, run_id, content)
VALUES (%s, %s, 'template', %s, %s)
"""
INSERT_CITATION = """
INSERT INTO agent_citation (run_id, source_type, source_id, page, chunk)
VALUES (%s, %s, %s, %s, %s)
"""


class PgRunLog:
    """Writes with an autocommit connection opened as role `barn_agent_ro`."""

    def __init__(self, conn: psycopg.Connection[Any], site_id: str) -> None:
        self._conn = conn
        self._site_id = site_id

    def record(self, run: RunRecord) -> None:
        finished = run.finished_at or datetime.now(UTC)
        with self._conn.transaction():
            self._conn.execute(
                INSERT_RUN,
                (
                    run.id,
                    self._site_id,
                    run.agent,
                    run.trigger,
                    run.locale,
                    run.llm_model,
                    run.status,
                    Jsonb(run.input),
                    Jsonb(run.output) if run.output is not None else None,
                    Jsonb(run.tool_calls),
                    run.error,
                    run.started_at,
                    finished,
                ),
            )
            with self._conn.cursor() as cur:
                cur.executemany(
                    INSERT_CITATION,
                    [
                        (run.id, c["type"], str(c["id"]), c.get("page"), c.get("chunk"))
                        for c in run.citations
                    ],
                )
            if run.briefing is not None:
                self._conn.execute(
                    INSERT_BRIEFING, (self._site_id, run.locale, run.id, Jsonb(run.briefing))
                )
