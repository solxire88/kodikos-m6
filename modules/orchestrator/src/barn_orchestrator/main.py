"""Command line: `demo` runs the shadow comparison and approval flow on simulated models;
`serve` starts the tool API.

`serve` starts with the two demo models, so Model Ops can be tried end to end. Without a
database everything is in memory. With DATABASE_URL set, proposals are rows in `agent_proposal`
(Model Ops creates them, a person approves them through the API, and this service applies them
when it hears `proposal_changed`) and the registry, bindings and schedules are saved to
`model_registry`, `signal_binding` and `model_schedule`, so they survive a restart and vision
can read them. An
empty database is seeded with the two demo models. Environment: AGENT_TOKEN_MODEL_OPS (required
for `serve`), TOOL_API_PORT (default 8100, where the API and agents expect it), DATABASE_URL and
SITE_ID (optional), LOG_LEVEL.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
from collections.abc import Mapping
from wsgiref.simple_server import make_server

from barn_orchestrator import __version__
from barn_orchestrator.api import make_app
from barn_orchestrator.demo import build, run
from barn_orchestrator.feed import feed_observations
from barn_orchestrator.store import PgProposalStore, PgRegistryStore, listen_and_apply

log = logging.getLogger("barn_orchestrator")


def tool_api_port(environ: Mapping[str, str]) -> int:
    """8100 unless TOOL_API_PORT (or the older ORCHESTRATOR_PORT) says otherwise."""
    return int(environ.get("TOOL_API_PORT") or environ.get("ORCHESTRATOR_PORT") or 8100)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-orchestrator")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("demo", help="shadow comparison and approval on simulated models")
    sub.add_parser("serve", help="tool API for Model Ops (in-memory demo state)")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.command == "demo":
        print(json.dumps(run(), indent=2))
        return 0
    if args.command == "serve":
        token = os.environ.get("AGENT_TOKEN_MODEL_OPS")
        if not token:
            log.error("AGENT_TOKEN_MODEL_OPS is not set")
            return 2
        port = tool_api_port(os.environ)
        orch = build()
        stop = threading.Event()
        database_url = os.environ.get("DATABASE_URL")
        if database_url:
            site_id = os.environ.get("SITE_ID", "site-dev")
            orch.store = PgProposalStore(database_url, site_id)
            orch.registry_store = PgRegistryStore(database_url, site_id)
            saved = orch.registry_store.load()
            if saved.models:  # a restart: the database is the truth, not the demo models
                orch.registry = saved
                orch.observations = {
                    k: v for k, v in orch.observations.items() if k in saved.models
                }
            elif not orch.persist():
                log.error("could not save the demo models to the database")
                return 2
            threading.Thread(
                target=listen_and_apply, args=(database_url, orch, stop), daemon=True
            ).start()
            threading.Thread(
                target=feed_observations, args=(database_url, site_id, orch, stop), daemon=True
            ).start()
        log.info(
            "barn-orchestrator %s: tool API on :%s (registry and proposals in %s)",
            __version__,
            port,
            "postgres" if database_url else "memory",
        )
        with make_server("", port, make_app(orch, {token: "model_ops"})) as server:
            try:
                server.serve_forever()
            finally:
                stop.set()
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
