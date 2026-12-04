"""System status: services, devices, disk, data gaps and whether any data is simulated.

Honesty rule (brief): when a camera, reader or wearable goes quiet the UI must say so.
A component with no heartbeat for STALE is reported `unknown`, never `ok`.
"""

from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from barn_api.alerts import message

STALE = timedelta(minutes=10)
DISK_DEGRADED_PCT = 85.0
DISK_DOWN_PCT = 95.0

DEVICE_KINDS = {"camera", "reader", "wearable", "env_sensor"}
DEVICE_STATUS = {"online": "ok", "degraded": "degraded", "offline": "down"}

# Sim data in the last day of any of these streams turns the SIMULATED banner on.
SIM_CHECK = """
SELECT EXISTS (SELECT 1 FROM alert WHERE site_id = %(site)s AND source = 'sim'
                 AND status IN ('open', 'acknowledged'))
    OR EXISTS (SELECT 1 FROM sensor_reading WHERE site_id = %(site)s AND source = 'sim'
                 AND ts > now() - interval '1 day')
    OR EXISTS (SELECT 1 FROM reader_event WHERE site_id = %(site)s AND source = 'sim'
                 AND ts > now() - interval '1 day')
    OR EXISTS (SELECT 1 FROM device_status WHERE site_id = %(site)s AND source = 'sim'
                 AND ts > now() - interval '1 day')
    OR EXISTS (SELECT 1 FROM system_health WHERE site_id = %(site)s AND source = 'sim'
                 AND ts > now() - interval '1 day') AS simulated
"""

Conn = psycopg.Connection[dict[str, Any]]


def gap_out(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "scope": row["scope"],
        "from": row["from_ts"],
        "to": row["to_ts"],
        "reason": message(row["reason_key"], row["reason_params"]),
    }


def active_gaps(conn: Conn, site_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, scope, from_ts, to_ts, reason_key, reason_params FROM data_gap"
        " WHERE site_id = %s AND to_ts IS NULL ORDER BY from_ts",
        (site_id,),
    ).fetchall()
    return [gap_out(r) for r in rows]


def gaps_between(
    conn: Conn, site_id: str, start: datetime, end: datetime | None
) -> list[dict[str, Any]]:
    """Gaps overlapping [start, end]; open gaps overlap everything after they began."""
    rows = conn.execute(
        "SELECT id, scope, from_ts, to_ts, reason_key, reason_params FROM data_gap"
        " WHERE site_id = %(site)s AND (to_ts IS NULL OR to_ts >= %(start)s)"
        " AND (%(end)s::timestamptz IS NULL OR from_ts <= %(end)s)"
        " ORDER BY from_ts DESC LIMIT 500",
        {"site": site_id, "start": start, "end": end},
    ).fetchall()
    return [gap_out(r) for r in rows]


def is_simulated(conn: Conn, site_id: str) -> bool:
    return bool(conn.execute(SIM_CHECK, {"site": site_id}).fetchone()["simulated"])


def _component(
    name: str,
    kind: str | None,
    status: str,
    last_seen: datetime | None,
    now: datetime,
    battery_pct: float | None = None,
) -> dict[str, Any]:
    msg = None
    if last_seen is None:
        status, msg = "unknown", message("status.never_seen", None)
    elif now - last_seen > STALE:
        status = "unknown"
        msg = message("status.stale", {"minutes": int((now - last_seen).total_seconds() // 60)})
    out: dict[str, Any] = {
        "component": name,
        "kind": kind,
        "status": status,
        "last_seen": last_seen,
        "message": msg,
    }
    if battery_pct is not None:
        out["battery_pct"] = battery_pct
    return out


def _disk(document_store: Path) -> dict[str, Any] | None:
    try:
        usage = shutil.disk_usage(document_store)
    except OSError:
        return None
    pct = round(usage.used * 100 / usage.total, 1)
    status = "ok" if pct < DISK_DEGRADED_PCT else "degraded" if pct < DISK_DOWN_PCT else "down"
    return {"pct": pct, "status": status}


def components(conn: Conn, site_id: str, now: datetime) -> list[dict[str, Any]]:
    """Latest heartbeat of every service and device, known devices with none as unknown."""
    services = conn.execute(
        "SELECT DISTINCT ON (component) component, status, ts FROM system_health"
        " WHERE site_id = %s ORDER BY component, ts DESC",
        (site_id,),
    ).fetchall()
    devices = conn.execute(
        """
        WITH latest AS (
            SELECT DISTINCT ON (device_id) device_id, device_kind, status, ts, battery_pct
            FROM device_status WHERE site_id = %(site)s ORDER BY device_id, ts DESC
        ), known AS (
            SELECT device_id, kind FROM device WHERE site_id = %(site)s
            UNION SELECT cam_id, 'camera' FROM camera WHERE site_id = %(site)s
            UNION SELECT reader_id, 'reader' FROM reader WHERE site_id = %(site)s
        )
        SELECT coalesce(l.device_id, k.device_id) AS device_id,
               coalesce(l.device_kind, k.kind) AS kind, l.status, l.ts, l.battery_pct
        FROM latest l FULL JOIN (SELECT DISTINCT ON (device_id) * FROM known) k
            ON k.device_id = l.device_id
        ORDER BY 2, 1
        """,
        {"site": site_id},
    ).fetchall()

    out = [_component(s["component"], "service", s["status"], s["ts"], now) for s in services]
    for d in devices:
        out.append(
            _component(
                d["device_id"],
                d["kind"] if d["kind"] in DEVICE_KINDS else None,
                DEVICE_STATUS.get(d["status"] or "", "unknown"),
                d["ts"],
                now,
                d["battery_pct"],
            )
        )
    return out


def overall(items: list[dict[str, Any]], gaps: list[dict[str, Any]]) -> str:
    statuses = {c["status"] for c in items}
    if any(c["status"] == "down" and c["kind"] in ("service", "disk") for c in items):
        return "down"
    if gaps or statuses - {"ok"}:
        return "degraded"
    return "ok"


def system_status(conn: Conn, site_id: str, now: datetime, document_store: Path) -> dict[str, Any]:
    items = components(conn, site_id, now)
    disk = _disk(document_store)
    if disk:
        items.append(
            {
                "component": "disk",
                "kind": "disk",
                "status": disk["status"],
                "last_seen": now,
                "message": message("status.disk_used", {"pct": disk["pct"]}),
            }
        )
    gaps = active_gaps(conn, site_id)
    return {
        "site_id": site_id,
        "overall": overall(items, gaps),
        "simulated": is_simulated(conn, site_id),
        "disk_usage_pct": disk["pct"] if disk else None,
        "components": items,
        "active_gaps": gaps,
    }
