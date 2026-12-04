"""The long-running reader service: bytes in from a source, events and heartbeats out over MQTT.

    source -> ReaderDevice.feed -> BufferedPublisher -> MqttLink.send
                     ^ tick() once a second (closes quiet passes, sends the heartbeat)

When the broker is unreachable the buffer holds messages and replays them, oldest first, after
the link comes back. `run` returns when `stop` is set, or when a source configured with
`stop_on_close` ends (the simulator).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from barn_edge_devices.buffer import BufferedPublisher
from barn_edge_devices.device import ReaderDevice
from barn_edge_devices.transport import Source, SourceClosed

log = logging.getLogger("barn_edge_devices")


class Link(Protocol):
    connected: bool


def run(
    device: ReaderDevice,
    source: Source,
    buffer: BufferedPublisher,
    link: Link,
    stop: threading.Event,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    tick_s: float = 1.0,
    read_s: float = 0.25,
) -> None:
    last_tick = time.monotonic() - tick_s
    last_link = buffer.connected
    try:
        while not stop.is_set():
            try:
                data = source.read(read_s)
            except SourceClosed:
                break
            if link.connected != last_link:
                sent = buffer.set_connected(link.connected)
                last_link = link.connected
                log.info("link %s, replayed %d", "up" if last_link else "down", sent)
            if data:
                device.feed(data, now())
            if time.monotonic() - last_tick >= tick_s:
                last_tick = time.monotonic()
                device.tick(now())
    finally:
        device.close(now())
        if link.connected:
            buffer.set_connected(True)
        log.info(
            "stopped: %d events, %d malformed, %d dropped, %d pending",
            device.events_sent,
            device.adapter.malformed,
            buffer.dropped,
            buffer.pending,
        )
