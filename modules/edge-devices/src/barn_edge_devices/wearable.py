"""Wearable publisher stub: a simulated collar that publishes straight to MQTT (ADR 0010).

Publishes `sensor.reading.v1` on `barn/{site}/device/{device_id}/reading/v1` and a retained
`device.status.v1`. Values are simulated (source `sim`) and plausible: body temperature near
38.6 degC, with a fever mode for demos.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

from barn_edge_devices.device import FW_VERSION, HEARTBEAT_S, Publisher, iso


class WearableStub:
    def __init__(
        self,
        *,
        site_id: str,
        device_id: str,
        publisher: Publisher,
        seed: int = 0,
        fever: bool = False,
        battery_pct: float = 100.0,
    ) -> None:
        self.site_id, self.device_id, self._pub = site_id, device_id, publisher
        self._rng = random.Random(seed)
        self.fever, self.battery_pct = fever, battery_pct
        self.started = datetime.now(UTC)

    def sample(self, now: datetime) -> dict[str, Any]:
        """One reading message: temperature, activity and rumination."""
        rng = self._rng
        temp = rng.gauss(40.0 if self.fever else 38.6, 0.15)
        self.battery_pct = max(0.0, self.battery_pct - 0.01)
        readings = [
            {"metric": "body_temp_c", "value": round(temp, 2), "unit": "degC", "window_s": 0},
            {
                "metric": "activity_index",
                "value": round(rng.uniform(40, 80), 1),
                "unit": "index",
                "window_s": 600,
            },
            {
                "metric": "rumination_min",
                "value": round(rng.uniform(3, 8), 1),
                "unit": "min",
                "window_s": 600,
            },
        ]
        return {
            "schema": "sensor.reading.v1",
            "ts": iso(now),
            "site_id": self.site_id,
            "source": "sim",
            "device_id": self.device_id,
            "device_kind": "wearable",
            "readings": readings,
        }

    def publish_reading(self, now: datetime) -> dict[str, Any]:
        msg = self.sample(now)
        self._pub.publish(f"barn/{self.site_id}/device/{self.device_id}/reading/v1", msg)
        return msg

    def publish_status(self, now: datetime) -> dict[str, Any]:
        msg = {
            "schema": "device.status.v1",
            "ts": iso(now),
            "site_id": self.site_id,
            "source": "sim",
            "device_id": self.device_id,
            "device_kind": "wearable",
            "status": "online" if self.battery_pct > 0 else "offline",
            "heartbeat_interval_s": HEARTBEAT_S,
            "battery_pct": round(self.battery_pct, 1),
            "fw_version": FW_VERSION,
        }
        self._pub.publish(
            f"barn/{self.site_id}/device/{self.device_id}/status/v1", msg, retain=True
        )
        return msg
