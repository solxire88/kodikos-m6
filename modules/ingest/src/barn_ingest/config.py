"""Settings from the environment (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass(frozen=True)
class Settings:
    site_id: str = "site-dev"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_client_id: str = "barn-ingest"
    database_url: str = ""
    bind_window_s: float = 2.0  # brief 3.3: tracks within ±2 s of a read are candidates
    # Frames wait this long (event time) before being written, so a read up to bind_window_s
    # later can still label them. Keep it above 2 * bind_window_s.
    hold_s: float = 5.0
    heartbeat_misses: int = 3  # missed heartbeats before a device counts as silent
    clock_skew_warn_ms: int = 3000
    flush_interval_s: float = 0.5
    batch_size: int = 5000
    ack_batch: int = 10  # flush and ack after this many messages; below mosquitto inflight (20)
    health_interval_s: float = 30.0
    directory_refresh_s: float = 60.0
    binding_half_life_s: float = 300.0  # id_confidence halves every 5 min since the read

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ.get
        return cls(
            site_id=env("SITE_ID", "site-dev"),
            mqtt_host=env("MQTT_HOST", "localhost"),
            mqtt_port=int(env("MQTT_PORT", "1883")),
            mqtt_username=env("MQTT_USERNAME") or None,
            mqtt_password=env("MQTT_PASSWORD") or None,
            mqtt_client_id=env("MQTT_CLIENT_ID", "barn-ingest"),
            database_url=env("DATABASE_URL", ""),
            bind_window_s=_f("BIND_WINDOW_S", 2.0),
            hold_s=_f("HOLD_S", 5.0),
            heartbeat_misses=int(env("HEARTBEAT_MISSES", "3")),
            clock_skew_warn_ms=int(env("CLOCK_SKEW_WARN_MS", "3000")),
            flush_interval_s=_f("FLUSH_INTERVAL_S", 0.5),
            batch_size=int(env("BATCH_SIZE", "5000")),
            ack_batch=int(env("ACK_BATCH", "10")),
            health_interval_s=_f("HEALTH_INTERVAL_S", 30.0),
            directory_refresh_s=_f("DIRECTORY_REFRESH_S", 60.0),
            binding_half_life_s=_f("BINDING_HALF_LIFE_S", 300.0),
        )
