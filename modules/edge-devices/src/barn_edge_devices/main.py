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
import signal
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_edge_devices import __version__
from barn_edge_devices.adapter import FdxbAdapter, UhfAdapter
from barn_edge_devices.buffer import BufferedPublisher
from barn_edge_devices.device import ReaderDevice
from barn_edge_devices.mqtt import MqttLink
from barn_edge_devices.runner import run
from barn_edge_devices.simulator import passes, serve
from barn_edge_devices.transport import Reconnecting, SerialSource, Source, TcpSource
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


def _open_source() -> tuple[Callable[[], Source], str]:
    """The reader's byte source from READER_KIND / READER_TCP / READER_PORT, and the data label."""
    kind = os.environ.get("READER_KIND", "uhf")
    if kind == "sim":
        _, port = serve("uhf", UHF_TAGS, seed=int(os.environ.get("SIM_SEED", "1")), gap_s=0.2)
        return (lambda: TcpSource("127.0.0.1", port)), "sim"
    tcp = os.environ.get("READER_TCP", "")
    if tcp:
        host, _, port_s = tcp.rpartition(":")
        return (lambda: TcpSource(host, int(port_s))), "real"
    port_path = os.environ.get("READER_PORT", "/dev/ttyUSB0")
    baud = int(os.environ.get("READER_BAUD", "9600"))
    return (lambda: SerialSource(port_path, baud)), "real"


def run_service() -> int:
    """Connect to Mosquitto (will set first) and publish a reader's events until SIGTERM."""
    kind = os.environ.get("READER_KIND", "uhf")
    opener, label = _open_source()
    buffer = BufferedPublisher(lambda topic, payload, retain: link.send(topic, payload, retain))
    adapter = FdxbAdapter() if kind == "lf" else UhfAdapter()
    device = ReaderDevice(
        site_id=os.environ.get("SITE_ID", "site-dev"),
        reader_id=os.environ.get("READER_ID", "reader-feed-1"),
        adapter=adapter,
        publisher=buffer,
        source=label,
    )
    link = MqttLink(
        host=os.environ.get("MQTT_HOST", "localhost"),
        port=int(os.environ.get("MQTT_PORT", "1883")),
        client_id=f"edge-{device.reader_id}",
        username=os.environ.get("MQTT_USERNAME", ""),
        password=os.environ.get("MQTT_PASSWORD", ""),
        will=device.last_will(),
    )
    buffer.set_connected(False)  # queue until the first connect
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    source = Reconnecting(opener)
    link.start()
    try:
        run(device, source, buffer, link, stop)
    finally:
        source.close()
        link.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-edge-devices")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("demo", help="reader simulator into a reader device, messages to stdout")
    p.add_argument("--kind", choices=("uhf", "fdxb"), default="uhf")
    p.add_argument("--outage", action="store_true", help="drop the link mid-run, then replay")
    p.add_argument("--seed", type=int, default=1)
    sub.add_parser("run", help="connect to MQTT and publish a reader's events (configured by env)")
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
    if args.command == "run":
        return run_service()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
