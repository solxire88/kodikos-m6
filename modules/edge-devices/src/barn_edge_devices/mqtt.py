"""The MQTT link: connect with a last-will, report whether the broker is reachable, send messages.

`MqttLink.send` has the signature `BufferedPublisher` expects and raises `OSError` when the link
is down, so the buffer queues instead of losing data. The will is set before the first connect
(brief 4.3): if the process dies or the network drops, the broker publishes it for us.

paho calls the callbacks on its own thread; they only flip `connected`. The runner reads that
flag from its own loop, so the buffer is only ever touched from one thread.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger("barn_edge_devices")

ClientFactory = Callable[[str], Any]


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
        client_factory: ClientFactory = _paho_client,
    ) -> None:
        self.host, self.port = host, port
        self.connected = False
        self.client = client_factory(client_id)
        if username:
            self.client.username_pw_set(username, password)
        if will is not None:
            topic, payload = will
            self.client.will_set(
                topic, json.dumps(payload, separators=(",", ":")), qos=1, retain=True
            )
        self.client.reconnect_delay_set(1, 30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(
        self, client: Any, userdata: Any, flags: Any, reason_code: Any, props: Any
    ) -> None:
        if getattr(reason_code, "is_failure", False):
            log.error("MQTT connect refused: %s", reason_code)
            return
        self.connected = True
        log.info("MQTT connected to %s:%s", self.host, self.port)

    def _on_disconnect(
        self, client: Any, userdata: Any, flags: Any, reason_code: Any, props: Any
    ) -> None:
        self.connected = False
        log.warning("MQTT disconnected: %s", reason_code)

    def start(self) -> None:
        """Non-blocking: paho connects and reconnects (1 to 30 s backoff) on its own thread."""
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def send(self, topic: str, payload: dict[str, Any], retain: bool) -> None:
        if not self.connected:
            raise OSError("mqtt not connected")
        info = self.client.publish(
            topic, json.dumps(payload, separators=(",", ":")), qos=1, retain=retain
        )
        if getattr(info, "rc", 0) != 0:
            raise OSError(f"mqtt publish failed: rc={info.rc}")

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()
