"""Database access: one connection per request, plus the audit log helper.

Routes that write call `conn.commit()` themselves before returning; anything not
committed is rolled back when the request ends.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
from fastapi import Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from barn_api.errors import ApiError


def get_conn(request: Request) -> Iterator[psycopg.Connection[dict[str, Any]]]:
    settings = request.app.state.settings
    if not settings.database_url:
        raise ApiError(503, "error.db.unavailable")
    try:
        conn = psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=5)
    except psycopg.OperationalError as exc:
        raise ApiError(503, "error.db.unavailable") from exc
    try:
        yield conn
    finally:
        if not conn.closed:
            conn.rollback()
            conn.close()


def audit(
    conn: psycopg.Connection[Any],
    *,
    site_id: str,
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: object | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit_log (site_id, user_id, action, entity_type, entity_id, details)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (
            site_id,
            user_id,
            action,
            entity_type,
            None if entity_id is None else str(entity_id),
            Jsonb(details or {}),
        ),
    )
