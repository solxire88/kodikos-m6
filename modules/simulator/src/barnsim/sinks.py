"""Where messages go: an MQTT broker, a JSON-lines file (dry run) or a list (tests)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import IO, Protocol

from barnsim import messages as m

log = logging.getLogger("barnsim.sink")


class Sink(Protocol):
    def send(self, msg: m.Message) -> None: ...
    def close(self) -> None: ...


class ListSink:
    def __init__(self) -> None:
        self.messages: list[m.Message] = []

    def send(self, msg: m.Message) -> None:
        self.messages.append(msg)

    def close(self) -> None:
        pass


class JsonlSink:
    """Dry run: one {"topic", "retain", "payload"} object per line, no broker needed."""

    def __init__(self, path: str | Path) -> None:
        self._fh: IO[str] = open(path, "w", encoding="utf-8")  # noqa: SIM115

    def send(self, msg: m.Message) -> None:
        line = {"topic": msg.topic, "retain": msg.retain, "payload": msg.payload}
        self._fh.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")

    def close(self) -> None:
        self._fh.close()


class MqttSink:
    """QoS 1 publisher. Sets its own last-will: simulator health 'down', retained."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str | None,
        password: str | None,
        will_topic: str,
        will_payload: dict,
        client_id: str = "barnsim",
    ) -> None:
        import paho.mqtt.client as mqtt

        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        if username:
            self._client.username_pw_set(username, password)
        self._client.will_set(will_topic, json.dumps(will_payload), qos=1, retain=True)
        self._client.max_inflight_messages_set(1000)
        self._client.max_queued_messages_set(0)
        self._client.connect(host, port, keepalive=30)
        self._client.loop_start()
        self._last = None
        self._sent = 0

    def send(self, msg: m.Message) -> None:
        payload = json.dumps(msg.payload, ensure_ascii=False, separators=(",", ":"))
        self._last = self._client.publish(msg.topic, payload, qos=1, retain=msg.retain)
        self._sent += 1
        if self._sent % 5000 == 0:  # backpressure: don't queue the whole backfill in memory
            self._last.wait_for_publish(timeout=60)

    def close(self) -> None:
        if self._last is not None:
            self._last.wait_for_publish(timeout=60)
        self._client.loop_stop()
        self._client.disconnect()
