"""config: cameras, zones and readers, read only (the Live page needs cameras and zones)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter

from barn_api.auth import Conn, User
from barn_api.system import components
from barn_contracts.http_models import Camera, Reader, Zone

router = APIRouter(tags=["config"])


def _statuses(conn: Conn, site_id: str) -> dict[str, str]:
    """Latest status per device id, 'unknown' when a device never reported or went quiet."""
    return {c["component"]: c["status"] for c in components(conn, site_id, datetime.now(UTC))}


@router.get("/config/cameras", operation_id="listCameras", response_model=list[Camera])
def list_cameras(user: User, conn: Conn) -> list[dict[str, Any]]:
    status = _statuses(conn, user.site_id)
    rows = conn.execute(
        "SELECT cam_id, name, coalesce(live_stream, cam_id) AS live_stream FROM camera"
        " WHERE site_id = %s ORDER BY cam_id",
        (user.site_id,),
    ).fetchall()
    return [{**r, "status": status.get(r["cam_id"], "unknown")} for r in rows]


@router.get("/config/zones", operation_id="listZones", response_model=list[Zone])
def list_zones(user: User, conn: Conn) -> list[dict[str, Any]]:
    return conn.execute(
        "SELECT id, name, cam_id, roi, reader_id FROM zone WHERE site_id = %s ORDER BY id",
        (user.site_id,),
    ).fetchall()


@router.get("/config/readers", operation_id="listReaders", response_model=list[Reader])
def list_readers(user: User, conn: Conn) -> list[dict[str, Any]]:
    status = _statuses(conn, user.site_id)
    rows = conn.execute(
        "SELECT r.reader_id, r.kind, r.tag_type, z.name AS zone FROM reader r"
        " LEFT JOIN zone z ON z.site_id = r.site_id AND z.reader_id = r.reader_id"
        " WHERE r.site_id = %s ORDER BY r.reader_id",
        (user.site_id,),
    ).fetchall()
    return [{**r, "status": status.get(r["reader_id"], "unknown")} for r in rows]
