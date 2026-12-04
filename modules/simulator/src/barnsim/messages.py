"""Topic and payload builders for every contract the simulator produces (contracts/mqtt/).

Every payload has source 'sim'. Latent state never appears outside sim.truth.v1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from barnsim import __version__
from barnsim.timeutil import iso

MODEL = {"name": "cow-behav", "version": "0.0.0-mock"}
FW_VERSION = f"barnsim-{__version__}"


@dataclass(order=True, frozen=True)
class Message:
    at: datetime  # true simulated time; publish order (payload ts may be drifted)
    seq: int  # tie-breaker that keeps generation order stable
    topic: str = field(compare=False)
    payload: dict[str, Any] = field(compare=False)
    retain: bool = field(default=False, compare=False)


class Topics:
    def __init__(self, site_id: str) -> None:
        self.base = f"barn/{site_id}"

    def obs(self, cam_id: str) -> str:
        return f"{self.base}/cam/{cam_id}/obs/v1"

    def read(self, reader_id: str) -> str:
        return f"{self.base}/reader/{reader_id}/read/v1"

    def reader_status(self, reader_id: str) -> str:
        return f"{self.base}/reader/{reader_id}/status/v1"

    def reading(self, device_id: str) -> str:
        return f"{self.base}/device/{device_id}/reading/v1"

    def device_status(self, device_id: str) -> str:
        return f"{self.base}/device/{device_id}/status/v1"

    def health(self, component: str) -> str:
        return f"{self.base}/health/{component}/v1"

    def truth(self) -> str:
        return f"{self.base}/sim/truth/v1"


def _base(schema: str, ts: datetime, site_id: str) -> dict[str, Any]:
    return {"schema": schema, "ts": iso(ts), "site_id": site_id, "source": "sim"}


def reader_event(
    ts: datetime,
    site_id: str,
    reader_id: str,
    antenna: int,
    tag_id: str,
    rssi: float,
    read_count: int,
    seq: int,
) -> dict[str, Any]:
    return {
        **_base("reader.event.v1", ts, site_id),
        "reader_id": reader_id,
        "antenna": antenna,
        "tag_id": tag_id,
        "tag_type": "uhf_epc",
        "rssi": round(rssi, 1),
        "read_count": read_count,
        "seq": seq,
    }


def sensor_reading(
    ts: datetime, site_id: str, device_id: str, kind: str, readings: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        **_base("sensor.reading.v1", ts, site_id),
        "device_id": device_id,
        "device_kind": kind,
        "readings": readings,
    }


def device_status(
    ts: datetime,
    site_id: str,
    device_id: str,
    kind: str,
    status: str,
    *,
    heartbeat_s: int,
    last_will: bool = False,
    reason_key: str | None = None,
    uptime_s: int | None = None,
    battery_pct: float | None = None,
    clock_skew_ms: int | None = None,
) -> dict[str, Any]:
    msg: dict[str, Any] = {
        **_base("device.status.v1", ts, site_id),
        "device_id": device_id,
        "device_kind": kind,
        "status": status,
        "last_will": last_will,
        "heartbeat_interval_s": heartbeat_s,
        "fw_version": FW_VERSION,
    }
    optional = {
        "reason_key": reason_key,
        "uptime_s": uptime_s,
        "battery_pct": battery_pct,
        "clock_skew_ms": clock_skew_ms,
    }
    msg.update({k: v for k, v in optional.items() if v is not None})
    return msg


def observation(
    ts: datetime,
    site_id: str,
    cam_id: str,
    frame_seq: int,
    tracks: list[dict[str, Any]],
    latency_ms: int,
) -> dict[str, Any]:
    return {
        **_base("cow.observation.v1", ts, site_id),
        "cam_id": cam_id,
        "frame_seq": frame_seq,
        "model": MODEL,
        "latency_ms": latency_ms,
        "tracks": tracks,
    }


def health(ts: datetime, site_id: str, status: str, checks: list[dict]) -> dict[str, Any]:
    return {
        **_base("system.health.v1", ts, site_id),
        "component": "simulator",
        "version": __version__,
        "status": status,
        "checks": checks,
    }


def truth(
    ts: datetime, site_id: str, scenario_id: str, seed: int, kind: str, **extra: Any
) -> dict[str, Any]:
    msg = {**_base("sim.truth.v1", ts, site_id), "scenario_id": scenario_id, "seed": seed}
    msg["kind"] = kind
    msg.update({k: v for k, v in extra.items() if v is not None})
    return msg
