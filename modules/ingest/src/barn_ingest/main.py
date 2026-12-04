"""barn-ingest: MQTT to Postgres.

barn-ingest                       live: subscribe to the broker (MQTT_* and DATABASE_URL)
barn-ingest --replay FILE.jsonl   write a recorded stream (simulator --dry-run output)
barn-ingest --replay F --dry-run  same, into memory; prints what would be written
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from barn_ingest import __version__
from barn_ingest.config import Settings
from barn_ingest.pipeline import Ingestor
from barn_ingest.repository import MemoryRepository, PgRepository, Repository

log = logging.getLogger("barn_ingest")


def replay(
    path: Path, ingestor: Ingestor, flush_every: int = 2000, judge_silence: bool = False
) -> dict:
    """Feed a JSONL stream of {"topic", "payload"} lines through the pipeline, by event time.

    A recording only proves what was sent, and a backfill sends status changes, not
    heartbeats, so by default replay takes gaps from explicit offline / last-will messages
    only. With judge_silence, missing heartbeats count too (against event time)."""
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            payload = rec["payload"]
            raw = payload if isinstance(payload, str) else json.dumps(payload)
            ingestor.handle(rec["topic"], raw.encode())
            if n % flush_every == 0:
                if not ingestor.flush():
                    raise RuntimeError("database write failed during replay")
                if ingestor.latest_ts is not None:
                    ingestor.tick(ingestor.latest_ts, idle=judge_silence)
    if not ingestor.finish():
        raise RuntimeError("database write failed during replay")
    if ingestor.latest_ts is not None:
        ingestor.tick(ingestor.latest_ts, idle=judge_silence)
        ingestor.flush()
    return ingestor.summary()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="barn-ingest",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--replay", type=Path, help="JSONL stream to write instead of MQTT")
    parser.add_argument("--dry-run", action="store_true", help="with --replay: no database")
    parser.add_argument(
        "--judge-silence",
        action="store_true",
        help="with --replay: open gaps for missing heartbeats too (off: explicit offline only)",
    )
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.dry_run and not args.replay:
        parser.error("--dry-run needs --replay")
    settings = Settings.from_env()

    repo: Repository
    if args.dry_run:
        repo = MemoryRepository()
    elif not settings.database_url:
        parser.error("DATABASE_URL is not set")
    else:
        repo = PgRepository(settings.database_url)

    if args.replay:
        summary = replay(args.replay, Ingestor(settings, repo), judge_silence=args.judge_silence)
        print(json.dumps(summary, indent=2, default=str))
        return 0 if not summary["rejected"] else 1

    from barn_ingest.mqtt_runner import MqttRunner

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    log.info("barn-ingest %s starting for %s", __version__, settings.site_id)
    MqttRunner(settings, lambda publish: Ingestor(settings, repo, publish)).run(stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
