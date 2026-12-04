"""Entry point: drain the document queue, then wait for `NOTIFY document_pending` or a poll tick.

Environment: DATABASE_URL (required), DOCUMENT_STORE (default ./storage/documents),
POLL_SECONDS (default 30), PDFTOTEXT (optional path to the binary), LOG_LEVEL.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path
from types import FrameType

import psycopg

from barn_docs_worker import __version__
from barn_docs_worker.extract import pdftotext_bin
from barn_docs_worker.worker import drain

log = logging.getLogger("barn_docs_worker")

WAIT_SLICE_S = 2.0  # how often a waiting worker checks for SIGTERM
MAX_BACKOFF_S = 60.0


class _Stop:
    requested = False

    def __call__(self, signum: int, frame: FrameType | None) -> None:
        log.info("signal %s: stopping after the current document", signum)
        self.requested = True


def _wait(conn: psycopg.Connection, poll_s: float, stop: _Stop) -> None:
    """Return on a notification, after `poll_s`, or when asked to stop."""
    deadline = time.monotonic() + poll_s
    while not stop.requested:
        left = deadline - time.monotonic()
        if left <= 0:
            return
        for _ in conn.notifies(timeout=min(WAIT_SLICE_S, left), stop_after=1):
            return


def run(database_url: str, store: Path, poll_s: float, once: bool, stop: _Stop) -> None:
    backoff = 1.0
    while not stop.requested:
        try:
            with psycopg.connect(database_url, autocommit=True) as conn:
                conn.execute("LISTEN document_pending")
                backoff = 1.0
                while not stop.requested:
                    handled = drain(conn, store)
                    if handled:
                        log.info("handled %d documents", handled)
                    if once:
                        return
                    _wait(conn, poll_s, stop)
        except psycopg.OperationalError as err:
            if once:
                raise
            log.warning("database unavailable (%s); retrying in %.0fs", err, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_S)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-docs-worker")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--once", action="store_true", help="drain the queue once and exit")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        log.error("DATABASE_URL is not set")
        return 2
    store = Path(os.environ.get("DOCUMENT_STORE", "./storage/documents"))
    poll_s = float(os.environ.get("POLL_SECONDS", "30"))
    if not pdftotext_bin():
        log.error("pdftotext not found: PDFs will fail with extraction.tool_missing")

    stop = _Stop()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("barn-docs-worker %s starting (store %s)", __version__, store)
    run(database_url, store, poll_s, args.once, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
