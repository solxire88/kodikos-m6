"""alerts: list, detail with evidence, acknowledge, staff feedback and the live SSE stream.

Detection creates, scores and closes alerts. The API may only set `acknowledged`
(contracts/db) and record feedback labels; it never changes a score or closes an alert.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from psycopg.rows import dict_row

from barn_api.alerts import ALERT_COLUMNS, alert_out, event_kind, split_evidence
from barn_api.auth import USER_COLUMNS, Conn, User, session_user_id
from barn_api.db import audit
from barn_api.errors import ApiError
from barn_api.routes.notes import NOTE_COLUMNS, note_out
from barn_contracts.http_models import (
    Alert,
    AlertDetail,
    AlertFeedback,
    AlertFeedbackCreate,
    AlertStatus,
    AlertType,
)

router = APIRouter(tags=["alerts"])

HEARTBEAT_SECONDS = 15.0
RESUME_LIMIT = 200


def _require_alert(conn: psycopg.Connection[Any], site_id: str, alert_id: int) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {ALERT_COLUMNS}, evidence FROM alert WHERE id = %s AND site_id = %s",
        (alert_id, site_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "error.alert.not_found", {"alert_id": alert_id})
    return row


@router.get("/alerts", operation_id="listAlerts")
def list_alerts(
    user: User,
    conn: Conn,
    status: AlertStatus | None = None,
    cow_id: str | None = None,
    type: AlertType | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    cursor: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> dict[str, Any]:
    """Newest first. `cursor` is the last id of the previous page."""
    rows = conn.execute(
        f"""
        SELECT {ALERT_COLUMNS} FROM alert
        WHERE site_id = %(site)s
          AND (%(status)s::text IS NULL OR status = %(status)s)
          AND (%(cow)s::text IS NULL OR cow_id = %(cow)s)
          AND (%(type)s::text IS NULL OR type = %(type)s)
          AND (%(from)s::timestamptz IS NULL OR opened_at >= %(from)s)
          AND (%(to)s::timestamptz IS NULL OR opened_at < %(to)s)
          AND (%(cursor)s::bigint IS NULL OR id < %(cursor)s)
        ORDER BY id DESC
        LIMIT %(limit)s
        """,
        {
            "site": user.site_id,
            "status": status.value if status else None,
            "cow": cow_id,
            "type": type.value if type else None,
            "from": from_,
            "to": to,
            "cursor": cursor,
            "limit": limit + 1,
        },
    ).fetchall()
    more = len(rows) > limit
    items = [Alert.model_validate(alert_out(r)).model_dump(mode="json") for r in rows[:limit]]
    return {"items": items, "next_cursor": str(rows[limit - 1]["id"]) if more else None}


@router.get("/alerts/stream", operation_id="streamAlerts")
def stream_alerts(
    request: Request,
    user_id: Annotated[int, Depends(session_user_id)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """SSE: event `alert` with an `AlertEvent`, `heartbeat` every 15 s, resume with
    `Last-Event-ID` (the event id is the alert's `updated_at` in microseconds)."""
    settings = request.app.state.settings
    if not settings.database_url:
        raise ApiError(503, "error.db.unavailable")
    try:
        conn = psycopg.connect(
            settings.database_url, row_factory=dict_row, autocommit=True, connect_timeout=5
        )
    except psycopg.OperationalError as exc:
        raise ApiError(503, "error.db.unavailable") from exc
    user = conn.execute(
        f"SELECT {USER_COLUMNS} FROM app_user WHERE id = %s AND NOT disabled", (user_id,)
    ).fetchone()
    if user is None:
        conn.close()
        raise ApiError(401, "error.auth.invalid_session")
    since = _parse_event_id(last_event_id)
    return StreamingResponse(
        alert_events(conn, settings.database_url, user["site_id"], since),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def _parse_event_id(value: str | None) -> datetime | None:
    if not value or not value.isdigit():
        return None
    try:
        return datetime.fromtimestamp(int(value) / 1_000_000, UTC)
    except (OverflowError, ValueError, OSError):
        return None


def _event_id(ts: datetime) -> str:
    return str(int(ts.timestamp() * 1_000_000))


def sse(event: str, data: Any, event_id: str | None = None) -> str:
    lines = [f"event: {event}"]
    if event_id:
        lines.append(f"id: {event_id}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'), default=str)}")
    return "\n".join(lines) + "\n\n"


def _alert_event(row: dict[str, Any]) -> str:
    alert = Alert.model_validate(alert_out(row)).model_dump(mode="json")
    return sse("alert", {"event": event_kind(row), "alert": alert}, _event_id(row["updated_at"]))


def alert_events(
    query_conn: psycopg.Connection[Any],
    database_url: str,
    site_id: str,
    since: datetime | None,
    heartbeat: float = HEARTBEAT_SECONDS,
) -> Iterator[str]:
    """LISTEN on `alert_changed` and forward this site's alerts. Runs in a worker thread;
    a dedicated connection listens while `query_conn` reads the changed rows."""
    listen = psycopg.connect(database_url, autocommit=True, connect_timeout=5)
    try:
        listen.execute("LISTEN alert_changed")
        yield "retry: 5000\n\n"
        if since is not None:  # resume: replay what changed while the client was away
            for row in query_conn.execute(
                f"SELECT {ALERT_COLUMNS} FROM alert WHERE site_id = %s AND updated_at > %s"
                " ORDER BY updated_at LIMIT %s",
                (site_id, since, RESUME_LIMIT),
            ).fetchall():
                yield _alert_event(row)
        while True:
            ids = {
                int(n.payload)
                for n in listen.notifies(timeout=heartbeat, stop_after=1)
                if n.payload.isdigit()
            }
            if not ids:
                yield sse("heartbeat", {"ts": datetime.now(UTC).isoformat()})
                continue
            for row in query_conn.execute(
                f"SELECT {ALERT_COLUMNS} FROM alert WHERE site_id = %s AND id = ANY(%s)"
                " ORDER BY updated_at",
                (site_id, sorted(ids)),
            ).fetchall():
                yield _alert_event(row)
    finally:
        listen.close()
        query_conn.close()


@router.get("/alerts/{alert_id}", operation_id="getAlert", response_model=AlertDetail)
def get_alert(alert_id: int, user: User, conn: Conn) -> dict[str, Any]:
    row = _require_alert(conn, user.site_id, alert_id)
    parts = split_evidence(row["evidence"], alert_id)
    clips = conn.execute(
        "SELECT id, cam_id, start_ts, end_ts, alert_id, sha256, retained FROM clip"
        " WHERE site_id = %s AND alert_id = %s ORDER BY start_ts",
        (user.site_id, alert_id),
    ).fetchall()
    notes = conn.execute(
        f"SELECT {NOTE_COLUMNS} FROM cow_note WHERE site_id = %s AND alert_id = %s"
        " AND deleted_at IS NULL ORDER BY created_at DESC",
        (user.site_id, alert_id),
    ).fetchall()
    feedback = conn.execute(
        "SELECT id, alert_id, user_id, label, comment, created_at FROM alert_feedback"
        " WHERE alert_id = %s ORDER BY created_at DESC, id DESC",
        (alert_id,),
    ).fetchall()
    return {
        **alert_out(row),
        "evidence": parts["evidence"],
        "record_context": parts["record_context"],
        "clips": clips,
        "notes": [note_out(n) for n in notes],
        "feedback": feedback,
    }


@router.post(
    "/alerts/{alert_id}/acknowledge", operation_id="acknowledgeAlert", response_model=Alert
)
def acknowledge_alert(alert_id: int, user: User, conn: Conn) -> dict[str, Any]:
    row = _require_alert(conn, user.site_id, alert_id)
    if row["status"] == "acknowledged":
        return alert_out(row)
    if row["status"] != "open":
        raise ApiError(409, "error.alert.closed", {"alert_id": alert_id, "status": row["status"]})
    updated = conn.execute(
        "UPDATE alert SET status = 'acknowledged', acknowledged_by = %s, acknowledged_at = now(),"
        f" updated_at = now() WHERE id = %s AND status = 'open' RETURNING {ALERT_COLUMNS}",
        (user.id, alert_id),
    ).fetchone()
    if updated is None:  # closed by detection in between
        raise ApiError(409, "error.alert.closed", {"alert_id": alert_id})
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="alert.acknowledge",
        entity_type="alert",
        entity_id=alert_id,
    )
    conn.commit()
    return alert_out(updated)


@router.post(
    "/alerts/{alert_id}/feedback",
    operation_id="submitAlertFeedback",
    status_code=201,
    response_model=AlertFeedback,
)
def submit_feedback(
    alert_id: int, body: AlertFeedbackCreate, user: User, conn: Conn
) -> dict[str, Any]:
    """A label for detection (confirmed, false alarm, vet called). It does not close the
    alert: detection decides that. The comment is untrusted text, stored as is."""
    _require_alert(conn, user.site_id, alert_id)
    row = conn.execute(
        "INSERT INTO alert_feedback (alert_id, user_id, label, comment) VALUES (%s, %s, %s, %s)"
        " RETURNING id, alert_id, user_id, label, comment, created_at",
        (alert_id, user.id, body.label.value, body.comment),
    ).fetchone()
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="alert.feedback",
        entity_type="alert",
        entity_id=alert_id,
        details={"label": body.label.value},
    )
    conn.commit()
    return row
