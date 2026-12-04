"""What to run: cameras, their zones and which model runs on each at what rate.

From the database (`cfg_v_camera_zone`, `cfg_v_model_schedule`, role `barn_vision`) or, without
one, from the environment for a single camera. The orchestrator changes the schedule; vision
reads it at start and when asked to reload.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from barn_contracts.model_adapter import Zone
from barn_vision.zones import zones_from_rows


@dataclass(frozen=True)
class Schedule:
    model_name: str
    model_version: str
    fps: float
    mode: str  # live | shadow


@dataclass
class CameraConfig:
    cam_id: str
    rtsp_path: str | None = None
    url: str | None = None  # explicit stream or file, overrides rtsp_path
    loop: bool = False
    zones: tuple[Zone, ...] = ()
    schedule: list[Schedule] = field(default_factory=list)

    def stream_url(self, go2rtc: str) -> str:
        if self.url:
            return self.url
        return f"{go2rtc.rstrip('/')}/{(self.rtsp_path or self.cam_id).lstrip('/')}"


def from_rows(
    zone_rows: list[dict[str, Any]], schedule_rows: list[dict[str, Any]]
) -> list[CameraConfig]:
    """Group view rows by camera. One schedule entry per (model, mode): the highest fps wins."""
    cams: dict[str, CameraConfig] = {}
    for r in zone_rows:
        cam = cams.setdefault(r["cam_id"], CameraConfig(r["cam_id"], r.get("rtsp_path")))
        if r.get("zone_name") and r.get("roi"):  # a camera with no zone yet comes back as NULLs
            cam.zones = (*cam.zones, *zones_from_rows([r]))
    best: dict[tuple[str, str, str, str], float] = {}
    for r in schedule_rows:
        key = (r["cam_id"], r["model_name"], r["model_version"], r["mode"])
        best[key] = max(best.get(key, 0.0), float(r["fps"]))
        cams.setdefault(r["cam_id"], CameraConfig(r["cam_id"]))
    for (cam_id, name, version, mode), fps in sorted(best.items()):
        cams[cam_id].schedule.append(Schedule(name, version, fps, mode))
    return list(cams.values())


def load_from_db(conn: Any, site_id: str) -> list[CameraConfig]:
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM cfg_v_camera_zone WHERE site_id = %s ORDER BY cam_id", (site_id,)
        )
        zones = cur.fetchall()
        cur.execute(
            "SELECT * FROM cfg_v_model_schedule WHERE site_id = %s ORDER BY cam_id", (site_id,)
        )
        schedule = cur.fetchall()
    return from_rows(zones, schedule)


def from_env(env: dict[str, str] | None = None) -> list[CameraConfig]:
    """One camera from CAMERA_ID, CAMERA_URL (rtsp:// or a file), CAMERA_LOOP, MODEL, FPS."""
    e = env if env is not None else dict(os.environ)
    url = e.get("CAMERA_URL")
    if not url:
        return []
    return [
        CameraConfig(
            cam_id=e.get("CAMERA_ID", "cam1"),
            url=url,
            loop=e.get("CAMERA_LOOP", "").lower() in ("1", "true", "yes")
            or not url.startswith("rtsp://"),
            schedule=[
                Schedule(
                    e.get("MODEL", "mock-cow-behaviour"),
                    e.get("MODEL_VERSION", "0.1.0"),
                    float(e.get("FPS", "2")),
                    "live",
                )
            ],
        )
    ]
