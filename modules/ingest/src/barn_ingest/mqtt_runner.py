"""Live mode: subscribe to the v1 wildcards and feed the pipeline.

At-least-once: the client uses a persistent session and manual acknowledgements. A message
is acknowledged only after the flush that follows it committed, so a crash or a database
outage makes the broker redeliver, and the idempotent inserts absorb the repeats. Camera
frames held for the binding window (hold_s) are acknowledged with that flush too, so a crash
can lose at most hold_s of track observations; everything else survives.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from datetime import UTC, datetime
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from barn_ingest.config import Settings
from barn_ingest.pipeline import Ingestor

log = logging.getLogger("barn_ingest.mqtt")

SUBSCRIPTIONS = (
    "barn/+/cam/+/obs/v1",
    "barn/+/reader/+/read/v1",
    "barn/+/reader/+/status/v1",
    "barn/+/device/+/reading/v1",
    "barn/+/device/+/status/v1",
    "barn/+/health/+/v1",
    "barn/+/sim/truth/v1",
)


class MqttRunner:
    def __init__(self, settings: Settings, make_ingestor) -> None:
        self.s = settings
        self.q: queue.Queue[tuple[str, bytes, int, int, int, datetime]] = queue.Queue()
        self.generation = 0  # bumped on every connect; message ids are per connection
        self.client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=settings.mqtt_client_id,
            clean_session=False,
            manual_ack=True,
        )
        if settings.mqtt_username:
            self.client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        self.client.reconnect_delay_set(1, 30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.ingestor: Ingestor = make_ingestor(self._publish)
        self.ingestor.mqtt_ok = False

    # ------------------------------------------------------------------ paho thread
    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT connect refused: %s", reason_code)
            return
        self.generation += 1
        client.subscribe([(t, 1) for t in SUBSCRIPTIONS])
        self.ingestor.mqtt_ok = True
        log.info("connected to %s:%s", self.s.mqtt_host, self.s.mqtt_port)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self.ingestor.mqtt_ok = False
        log.warning("MQTT disconnected: %s", reason_code)

    def _on_message(self, client, userdata, msg) -> None:
        self.q.put((msg.topic, msg.payload, msg.mid, msg.qos, self.generation, datetime.now(UTC)))

    def _publish(self, topic: str, payload: dict[str, Any]) -> None:
        self.client.publish(topic, json.dumps(payload, separators=(",", ":")), qos=1, retain=True)

    # ------------------------------------------------------------------ main thread
    def run(self, stop: threading.Event) -> None:
        self.client.connect_async(self.s.mqtt_host, self.s.mqtt_port, keepalive=30)
        self.client.loop_start()
        acks: list[tuple[int, int, int]] = []
        last_flush = time.monotonic()
        ing = self.ingestor
        try:
            while not stop.is_set():
                try:
                    topic, raw, mid, qos, gen, received = self.q.get(
                        timeout=self.s.flush_interval_s
                    )
                    ing.handle(topic, raw, received)
                    if qos > 0:
                        acks.append((mid, qos, gen))
                except queue.Empty:
                    pass
                busy = not self.q.empty()
                due = time.monotonic() - last_flush >= self.s.flush_interval_s
                if len(acks) >= self.s.ack_batch or due:
                    last_flush = time.monotonic()
                    if ing.flush(datetime.now(UTC)):
                        self._ack(acks)
                    ing.tick(datetime.now(UTC), idle=not busy)
        finally:
            if ing.finish():
                self._ack(acks)
            self.client.loop_stop()
            self.client.disconnect()
            log.info("stopped: %s", json.dumps(ing.summary(), default=str))

    def _ack(self, acks: list[tuple[int, int, int]]) -> None:
        """Acknowledge in arrival order, as MQTT requires. Ids from an earlier connection are
        dropped: the broker redelivers those messages and the inserts ignore the repeats."""
        for mid, qos, gen in acks:
            if gen == self.generation:
                self.client.ack(mid, qos)
        acks.clear()
