"""`system.health.v1` heartbeat so the status page can show the document worker.

Publishes retained to `barn/{site}/health/docs-worker/v1` every `INTERVAL_S` and sets a
last-will with status `down`. Off when MQTT_HOST is not set (the worker needs no broker).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from barn_docs_worker import __version__

log = logging.getLogger("barn_docs_worker")

COMPONENT = "docs-worker"
INTERVAL_S = 30.0


def _paho(client_id: str) -> Any:
    import paho.mqtt.client as mqtt
    from paho.mqtt.enums import CallbackAPIVersion

    return mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)


def _iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Health:
    def __init__(
        self,
        *,
        site_id: str,
        host: str,
        port: int = 1883,
        username: str = "",
        password: str = "",
        client_factory: Callable[[str], Any] = _paho,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.site_id, self.host, self.port = site_id, host, port
        self.topic = f"barn/{site_id}/health/{COMPONENT}/v1"
        self._clock = clock
        self._last: float | None = None
        self.connected = False
        self.client = client_factory(f"{COMPONENT}-{site_id}")
        if username:
            self.client.username_pw_set(username, password)
        self.client.will_set(
            self.topic, json.dumps(self.payload("down", [], datetime.now(UTC))), qos=1, retain=True
        )
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(self, client: Any, userdata: Any, flags: Any, rc: Any, props: Any) -> None:
        self.connected = not getattr(rc, "is_failure", False)

    def _on_disconnect(self, client: Any, userdata: Any, flags: Any, rc: Any, props: Any) -> None:
        self.connected = False

    def start(self) -> None:
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self) -> None:
        if self.connected:
            self.client.publish(
                self.topic,
                json.dumps(self.payload("down", [], datetime.now(UTC))),
                qos=1,
                retain=True,
            )
        self.client.loop_stop()
        self.client.disconnect()

    def payload(self, status: str, checks: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
        return {
            "schema": "system.health.v1",
            "ts": _iso(now),
            "site_id": self.site_id,
            "source": "real",
            "component": COMPONENT,
            "version": __version__,
            "status": status,
            "checks": checks,
        }

    def beat(self, status: str, checks: list[dict[str, Any]]) -> bool:
        """Publish if the interval has passed and the broker is reachable. True when sent."""
        now = self._clock()
        if self._last is not None and now - self._last < INTERVAL_S:
            return False
        if not self.connected:
            return False
        self._last = now
        self.client.publish(
            self.topic,
            json.dumps(self.payload(status, checks, datetime.now(UTC))),
            qos=1,
            retain=True,
        )
        return True
