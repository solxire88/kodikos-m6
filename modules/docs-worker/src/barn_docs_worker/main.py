"""Entry point: drain the document queue, then wait for `NOTIFY document_pending` or a poll tick.

Environment: DATABASE_URL (required, except with --load-samples), DOCUMENT_STORE (default
./storage/documents), POLL_SECONDS (default 30), PDFTOTEXT (optional path to the binary), LOG_LEVEL,
TESSERACT_LANGS (default ara+eng), OCR (off to skip OCR), MQTT_HOST/MQTT_PORT/MQTT_USERNAME/
MQTT_PASSWORD + SITE_ID (publish a health heartbeat; off when MQTT_HOST is unset).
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
from barn_docs_worker.checksums import CHECK_EVERY, verify_checksums
from barn_docs_worker.extract import ocr_enabled, pdftotext_bin, tesseract_bin
from barn_docs_worker.health import Health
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


def _checks(conn: psycopg.Connection, handled: int) -> tuple[str, list[dict]]:
    pending = conn.execute(
        "SELECT count(*) FROM cow_document WHERE extraction_status = 'pending'"
    ).fetchone()
    ocr_ok = not ocr_enabled() or tesseract_bin() is not None
    checks: list[dict] = [
        {"name": "db", "status": "ok"},
        {"name": "queue_pending", "status": "ok", "value": float(pending[0] if pending else 0)},
        {
            "name": "ocr",
            "status": "ok" if ocr_ok else "degraded",
            **({} if ocr_ok else {"message_key": "health.docs_worker.ocr_missing"}),
        },
    ]
    return ("ok" if ocr_ok else "degraded"), checks


def run(
    database_url: str,
    store: Path,
    poll_s: float,
    once: bool,
    stop: _Stop,
    health: Health | None = None,
) -> None:
    backoff = 1.0
    last_verify: float | None = None
    while not stop.requested:
        try:
            with psycopg.connect(database_url, autocommit=True) as conn:
                conn.execute("LISTEN document_pending")
                backoff = 1.0
                while not stop.requested:
                    handled = drain(conn, store)
                    if handled:
                        log.info("handled %d documents", handled)
                    if (
                        last_verify is None
                        or time.monotonic() - last_verify >= CHECK_EVERY.total_seconds()
                    ):
                        last_verify = time.monotonic()
                        counts = verify_checksums(conn, store)
                        if counts:
                            log.info("checksum check: %s", dict(counts))
                    if health is not None:
                        health.beat(*_checks(conn, handled))
                    if once:
                        return
                    _wait(conn, poll_s, stop)
        except psycopg.OperationalError as err:
            if once:
                raise
            log.warning("database unavailable (%s); retrying in %.0fs", err, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_S)


def _load_samples(api_url: str) -> int:
    from barn_docs_worker.samples import SamplesError, load_samples

    username = os.environ.get("SAMPLES_USERNAME")
    password = os.environ.get("SAMPLES_PASSWORD")
    if not username or not password:
        log.error("SAMPLES_USERNAME and SAMPLES_PASSWORD must be set (an admin of the API)")
        return 2
    try:
        uploaded, skipped = load_samples(api_url, username, password)
    except SamplesError as exc:
        log.error("could not load the samples: %s", exc)
        return 1
    log.info("sample reference documents: %d uploaded, %d already there", uploaded, skipped)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-docs-worker")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--once", action="store_true", help="drain the queue once and exit")
    parser.add_argument(
        "--load-samples",
        metavar="API_URL",
        help="upload the sample reference documents through the API (admin login from"
        " SAMPLES_USERNAME and SAMPLES_PASSWORD) and exit",
    )
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.load_samples:
        return _load_samples(args.load_samples)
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
    health: Health | None = None
    if os.environ.get("MQTT_HOST") and not args.once:
        health = Health(
            site_id=os.environ.get("SITE_ID", "site-dev"),
            host=os.environ["MQTT_HOST"],
            port=int(os.environ.get("MQTT_PORT", "1883")),
            username=os.environ.get("MQTT_USERNAME", ""),
            password=os.environ.get("MQTT_PASSWORD", ""),
        )
        health.start()
    try:
        run(database_url, store, poll_s, args.once, stop, health)
    finally:
        if health is not None:
            health.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
