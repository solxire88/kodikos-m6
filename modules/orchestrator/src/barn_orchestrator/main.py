"""Command line: `demo` runs the shadow comparison and approval flow on simulated models;
`serve` starts the tool API.

`serve` keeps its state in memory in this phase and starts with the two demo models, so Model
Ops can be tried end to end. Environment: AGENT_TOKEN_MODEL_OPS (required for `serve`),
ORCHESTRATOR_PORT (default 8001), LOG_LEVEL.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from wsgiref.simple_server import make_server

from barn_orchestrator import __version__
from barn_orchestrator.api import make_app
from barn_orchestrator.demo import build, run

log = logging.getLogger("barn_orchestrator")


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
        port = int(os.environ.get("ORCHESTRATOR_PORT", "8001"))
        log.info(
            "barn-orchestrator %s: tool API on :%s (demo models, in-memory)", __version__, port
        )
        with make_server("", port, make_app(build(), {token: "model_ops"})) as server:
            server.serve_forever()
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
