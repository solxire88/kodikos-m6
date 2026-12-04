"""A reader as the system sees it: bytes in, `reader.event.v1` and `device.status.v1` out.

Wire-up: transport bytes -> adapter (parse) -> deduper (merge) -> validated event -> publisher.
The publisher is normally a `BufferedPublisher`, so an outage loses nothing until its queue is
full. The device publishes straight to MQTT (ADR 0010); there is no gateway.

Status: an `online` heartbeat (retained) every `HEARTBEAT_S` and when the status changes. The
MQTT last-will, `offline` with `last_will: true` (retained), must be set by whoever connects:
`last_will()` returns its topic and payload.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Protocol

from barn_contracts import errors
from barn_edge_devices.adapter import ReaderAdapter
from barn_edge_devices.dedup import Deduper, Merged

log = logging.getLogger("barn_edge_devices")

HEARTBEAT_S = 30
FW_VERSION = "edge-devices/0.1.0"


class Publisher(Protocol):
    def publish(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None: ...


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class ReaderDevice:
    def __init__(
        self,
        *,
        site_id: str,
        reader_id: str,
        adapter: ReaderAdapter,
        publisher: Publisher,
        source: str = "real",
        deduper: Deduper | None = None,
        started: datetime | None = None,
    ) -> None:
        self.site_id, self.reader_id, self.source = site_id, reader_id, source
        self.adapter, self._pub = adapter, publisher
        self.deduper = deduper or Deduper()
        self.started = started or datetime.now(UTC)
        self.seq = 0
        self.events_sent = 0
        self.dropped_invalid = 0
        self._last_status: datetime | None = None

    @property
    def read_topic(self) -> str:
        return f"barn/{self.site_id}/reader/{self.reader_id}/read/v1"

    @property
    def status_topic(self) -> str:
        return f"barn/{self.site_id}/reader/{self.reader_id}/status/v1"

    def feed(self, data: bytes, now: datetime) -> None:
        """Bytes from the reader. Finished tag passes are published; open ones wait for tick()."""
        for read in self.adapter.feed(data, now):
            for merged in self.deduper.add(read):
                self._publish_event(merged)

    def tick(self, now: datetime) -> None:
        """Close quiet tag passes and send the heartbeat when due. Call about once a second."""
        for merged in self.deduper.flush(now):
            self._publish_event(merged)
        due = self._last_status is None or (now - self._last_status).total_seconds() >= HEARTBEAT_S
        if due:
            self._pub.publish(self.status_topic, self._status("online", now), retain=True)
            self._last_status = now

    def close(self, now: datetime) -> None:
        """Orderly shutdown: send what is open and say offline (not as a last-will)."""
        for merged in self.deduper.flush_all():
            self._publish_event(merged)
        self._pub.publish(self.status_topic, self._status("offline", now), retain=True)

    def last_will(self, now: datetime | None = None) -> tuple[str, dict[str, Any]]:
        """Topic and payload for the MQTT connect's will message."""
        payload = self._status("offline", now or datetime.now(UTC))
        payload["last_will"] = True
        payload["reason_key"] = "device.connection_lost"
        return self.status_topic, payload

    def _publish_event(self, m: Merged) -> None:
        event = {
            "schema": "reader.event.v1",
            "ts": iso(m.ts),
            "site_id": self.site_id,
            "source": self.source,
            "reader_id": self.reader_id,
            "antenna": m.antenna,
            "tag_id": m.tag_id,
            "tag_type": m.tag_type,
            "rssi": m.rssi,
            "read_count": m.read_count,
            "seq": self.seq,
        }
        problems = errors("reader.event.v1", event)
        if problems:
            self.dropped_invalid += 1
            log.error("reader event dropped, invalid: %s", problems[0])
            return
        self.seq += 1
        self._pub.publish(self.read_topic, event)
        self.events_sent += 1

    def _status(self, status: str, now: datetime) -> dict[str, Any]:
        return {
            "schema": "device.status.v1",
            "ts": iso(now),
            "site_id": self.site_id,
            "source": self.source,
            "device_id": self.reader_id,
            "device_kind": "reader",
            "status": status,
            "heartbeat_interval_s": HEARTBEAT_S,
            "uptime_s": max(0, int((now - self.started).total_seconds())),
            "fw_version": FW_VERSION,
        }
