"""Command line: explain one alert, write the morning briefing, or run the Model Ops comparison.

Environment: API_BASE_URL (default http://localhost:8000/api/v1), AGENT_TOKEN_HERD_INSIGHTS,
ORCHESTRATOR_BASE_URL (default http://localhost:8001) + AGENT_TOKEN_MODEL_OPS for `model-ops`,
LLM_BASE_URL / LLM_MODEL / LLM_API_KEY, DATABASE_URL + SITE_ID (log runs to Postgres as role
barn_agent_ro; without DATABASE_URL runs are only printed), LOG_LEVEL.

`--scenario NAME` serves the tools from fixtures/scenarios/NAME.json instead of the API.
`--no-llm` skips the LLM and prints the template text.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Any

import httpx
import psycopg

from barn_agents import __version__, model_ops, records, supervisor
from barn_agents.insights import AGENT, explain_alert, make_briefing
from barn_agents.llm import LLM, OpenAICompatibleLLM
from barn_agents.messages import render
from barn_agents.runlog import MemoryRunLog, PgRunLog, RunLog
from barn_agents.testing import load_scenario, stub_client
from barn_agents.tools import ToolClient, ToolError

log = logging.getLogger("barn_agents")


def _tools(scenario: str | None) -> tuple[ToolClient, str | None]:
    if scenario:
        data = load_scenario(scenario)
        return ToolClient(AGENT, {"api": stub_client(data["tools"])}), data.get("alert_id")
    client = httpx.Client(
        base_url=os.environ.get("API_BASE_URL", "http://localhost:8000/api/v1"),
        headers={"X-Agent-Token": os.environ.get("AGENT_TOKEN_HERD_INSIGHTS", "")},
        timeout=30.0,
    )
    return ToolClient(AGENT, {"api": client}), None


def _records_tools(scenario: str | None) -> ToolClient:
    if scenario:
        return ToolClient(records.AGENT, {"api": stub_client(load_scenario(scenario)["tools"])})
    client = httpx.Client(
        base_url=os.environ.get("API_BASE_URL", "http://localhost:8000/api/v1"),
        headers={"X-Agent-Token": os.environ.get("AGENT_TOKEN_RECORDS", "")},
        timeout=30.0,
    )
    return ToolClient(records.AGENT, {"api": client})


def _model_ops_tools(scenario: str | None) -> ToolClient:
    if scenario:
        stub = stub_client(load_scenario(scenario)["tools"])
        return ToolClient(model_ops.AGENT, {"orchestrator": stub})
    client = httpx.Client(
        base_url=os.environ.get("ORCHESTRATOR_BASE_URL", "http://localhost:8001"),
        headers={"X-Agent-Token": os.environ.get("AGENT_TOKEN_MODEL_OPS", "")},
        timeout=60.0,
    )
    return ToolClient(model_ops.AGENT, {"orchestrator": client})


def _runlog() -> tuple[RunLog, psycopg.Connection[Any] | None]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return MemoryRunLog(), None
    conn = psycopg.connect(url, autocommit=True)
    conn.execute("SET ROLE barn_agent_ro")
    return PgRunLog(conn, os.environ.get("SITE_ID", "site-dev")), conn


def _ask(args: argparse.Namespace, runlog: RunLog, conn: psycopg.Connection[Any] | None) -> int:
    herd, _ = _tools(args.scenario)
    ops = _model_ops_tools(args.ops_scenario if args.scenario else None)
    llm: LLM | None = None if args.no_llm else OpenAICompatibleLLM.from_env()
    rec = _records_tools(args.records_scenario if args.scenario else None)
    team = supervisor.Team(
        herd_tools=herd, model_ops_tools=ops, runlog=runlog, llm=llm, records_tools=rec
    )
    request = {
        "text": args.text,
        "task": args.task,
        "alert_id": args.alert_id,
        "locale": args.locale,
        "cow": args.cow,
        "note_id": args.note_id,
        "document_id": args.document_id,
    }
    try:
        answer = supervisor.handle(request, team)
    finally:
        if conn is not None:
            conn.close()
    print(json.dumps(answer.to_dict(), ensure_ascii=False, indent=2))
    return 0 if answer.status == "ok" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-agents")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")
    for name in ("explain", "briefing"):
        p = sub.add_parser(name)
        p.add_argument("--locale", choices=("en", "ar"), default="en")
        p.add_argument("--scenario", help="use stub tools from fixtures/scenarios/<name>.json")
        p.add_argument("--no-llm", action="store_true", help="skip the LLM, print the template")
        if name == "explain":
            p.add_argument("--alert-id", help="alert to explain (default: the scenario's)")
    p = sub.add_parser("model-ops", help="compare the live model with its shadow version")
    p.add_argument("--locale", choices=("en", "ar"), default="en")
    p.add_argument("--scenario", help="use stub tools from fixtures/scenarios/<name>.json")
    p = sub.add_parser("ask", help="route a request to the right agent (LangGraph Supervisor)")
    p.add_argument("text", nargs="?", default="", help="what you want, in English or Arabic")
    p.add_argument("--task", choices=sorted(supervisor.ROUTES), help="skip routing, run this task")
    p.add_argument("--alert-id", help="alert to explain")
    p.add_argument("--cow", help="cow (farm number, name or tag) for draft_events")
    p.add_argument("--note-id", help="note to read for draft_events")
    p.add_argument("--document-id", help="document to read for draft_events")
    p.add_argument(
        "--records-scenario", default="records_note_4102", help="stub scenario for Records"
    )
    p.add_argument("--locale", choices=("en", "ar"), help="default: detected from the text")
    p.add_argument("--scenario", help="use stub tools from fixtures/scenarios/<name>.json")
    p.add_argument(
        "--ops-scenario", default="model_ops_cow_counter", help="stub scenario for Model Ops"
    )
    p.add_argument("--no-llm", action="store_true", help="route by keywords, print templates")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if not args.command:
        parser.print_help()
        return 0

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every request URL at INFO
    runlog, conn = _runlog()
    if args.command == "model-ops":
        try:
            report = model_ops.compare_and_propose(_model_ops_tools(args.scenario), runlog)
            text = "\n".join(render(p["message"], args.locale) for p in report.paragraphs)
            print(json.dumps({**report.to_dict(), "rendered": text}, ensure_ascii=False, indent=2))
        except ToolError as err:
            log.error("tool call failed: %s", err)
            return 1
        finally:
            if conn is not None:
                conn.close()
        return 0
    if args.command == "ask":
        return _ask(args, runlog, conn)
    tools, default_alert = _tools(args.scenario)
    llm: LLM | None = None if args.no_llm else OpenAICompatibleLLM.from_env()
    try:
        if args.command == "explain":
            alert_id = args.alert_id or default_alert
            if not alert_id:
                parser.error("explain needs --alert-id (or a --scenario)")
            result = explain_alert(alert_id, args.locale, tools, llm, runlog)
            print(
                json.dumps(
                    {**result.to_dict(), "rendered": result.render()}, ensure_ascii=False, indent=2
                )
            )
        else:
            content = make_briefing(args.locale, tools, runlog)
            text = "\n".join(
                render(p["message"], args.locale)
                for section in content["sections"]
                for p in section["paragraphs"]
            )
            print(json.dumps({**content, "rendered": text}, ensure_ascii=False, indent=2))
    except ToolError as err:
        log.error("tool call failed: %s", err)
        return 1
    finally:
        if conn is not None:
            conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
