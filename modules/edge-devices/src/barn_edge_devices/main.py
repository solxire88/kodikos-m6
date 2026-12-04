"""Command line. `demo` runs a reader simulator over TCP into a reader device and prints the
messages (one JSON line each: topic, retain, payload). No broker or hardware is needed.

`--outage` drops the link for the middle of the run: messages wait in the buffer and are
replayed in order afterwards.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_edge_devices import __version__
from barn_edge_devices.adapter import FdxbAdapter, UhfAdapter
from barn_edge_devices.buffer import BufferedPublisher
from barn_edge_devices.device import ReaderDevice
from barn_edge_devices.simulator import passes
from barn_edge_devices.wearable import WearableStub

log = logging.getLogger("barn_edge_devices")

UHF_TAGS = ["E2801160600002054C1D3A6B", "E2801160600002054C1D3A6C", "E2801160600002054C1D3A6D"]
FDXB_TAGS = ["985112345678901", "985112345678902", "985112345678903"]


def _print(topic: str, payload: dict[str, Any], retain: bool) -> None:
    print(json.dumps({"topic": topic, "retain": retain, "payload": payload}))


def run_demo(kind: str, outage: bool, seed: int) -> None:
    start = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    pub = BufferedPublisher(_print)
    adapter = UhfAdapter() if kind == "uhf" else FdxbAdapter()
    reader = ReaderDevice(
        site_id="site-dev",
        reader_id="reader-feed-1",
        adapter=adapter,
        publisher=pub,
        source="sim",
        started=start,
    )
    tags = UHF_TAGS if kind == "uhf" else FDXB_TAGS
    wearable = WearableStub(site_id="site-dev", device_id="collar-1", publisher=pub, seed=seed)
    now = start
    reader.tick(now)
    for n, burst in enumerate(passes(kind, tags, seed=seed)):
        if outage and n == 1:
            pub.set_connected(False)
        if outage and n == 2:
            pub.set_connected(True)
        for chunk in burst:
            now += timedelta(milliseconds=200)
            reader.feed(chunk, now)
        now += timedelta(seconds=5)
        reader.tick(now)
        wearable.publish_reading(now)
    reader.close(now + timedelta(seconds=3))
    pub.set_connected(True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-edge-devices")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("demo", help="reader simulator into a reader device, messages to stdout")
    p.add_argument("--kind", choices=("uhf", "fdxb"), default="uhf")
    p.add_argument("--outage", action="store_true", help="drop the link mid-run, then replay")
    p.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.command == "demo":
        run_demo(args.kind, args.outage, args.seed)
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
