"""MQTT link for the vision process: publish observations and health, receive simulator truth.

Observations are perishable: while the broker is away they are dropped and counted, not queued
(a minute-old frame is not worth replaying, and a queue would delay the live ones). Retained
messages (health) are remembered and sent again on reconnect. The last-will says `down` for the
whole process, so a crash shows on the status page even if no camera worker could say so.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger("barn_vision")


def _paho_client(client_id: str) -> Any:
    import paho.mqtt.client as mqtt
    from paho.mqtt.enums import CallbackAPIVersion

    return mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)


class MqttLink:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        client_id: str,
        username: str = "",
        password: str = "",
        will: tuple[str, dict[str, Any]] | None = None,
        client_factory: Callable[[str], Any] = _paho_client,
    ) -> None:
        self.host, self.port = host, port
        self.connected = False
        self.dropped = 0
        self._retained: dict[str, str] = {}
        self._subs: dict[str, Callable[[dict[str, Any]], None]] = {}
        self.client = client_factory(client_id)
        if username:
            self.client.username_pw_set(username, password)
        if will is not None:
            self.client.will_set(
                will[0], json.dumps(will[1], separators=(",", ":")), qos=1, retain=True
            )
        self.client.reconnect_delay_set(1, 30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def subscribe(self, topic: str, handler: Callable[[dict[str, Any]], None]) -> None:
        self._subs[topic] = handler
        if self.connected:
            self.client.subscribe(topic, qos=1)

    def _on_connect(self, client: Any, userdata: Any, flags: Any, rc: Any, props: Any) -> None:
        if getattr(rc, "is_failure", False):
            log.error("MQTT connect refused: %s", rc)
            return
        self.connected = True
        log.info("MQTT connected to %s:%s", self.host, self.port)
        for topic in self._subs:
            client.subscribe(topic, qos=1)
        for topic, body in self._retained.items():
            client.publish(topic, body, qos=1, retain=True)

    def _on_disconnect(self, client: Any, userdata: Any, flags: Any, rc: Any, props: Any) -> None:
        self.connected = False
        log.warning("MQTT disconnected: %s", rc)

    def _on_message(self, client: Any, userdata: Any, msg: Any) -> None:
        handler = self._subs.get(msg.topic)
        if handler is None:
            return
        try:
            handler(json.loads(msg.payload))
        except (ValueError, TypeError):
            log.warning("unreadable message on %s", msg.topic)

    def start(self) -> None:
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def publish(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None:
        body = json.dumps(payload, separators=(",", ":"))
        if retain:
            self._retained[topic] = body
        if not self.connected:
            if not retain:
                self.dropped += 1
            return
        self.client.publish(topic, body, qos=1, retain=retain)

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()


class TruthCache:
    """Latest simulator position per cow, for the mock model (it reads truth, not pixels)."""

    def __init__(self, max_age_s: float = 5.0) -> None:
        self._latest: dict[str, tuple[float, dict[str, Any]]] = {}
        self._max_age_s = max_age_s

    def update(self, payload: dict[str, Any], now: float) -> None:
        if payload.get("kind") == "position" and payload.get("cow_id"):
            self._latest[payload["cow_id"]] = (now, payload)

    def snapshot(self, now: float) -> tuple[dict[str, Any], ...]:
        return tuple(p for t, p in self._latest.values() if now - t <= self._max_age_s)
