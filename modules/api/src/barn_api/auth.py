"""Who is calling: session token from `Authorization: Bearer` or the HttpOnly cookie."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

import psycopg
from fastapi import Depends, Request

from barn_api.db import get_conn
from barn_api.errors import ApiError
from barn_api.security import read_token

COOKIE_NAME = "barn_session"


@dataclass(frozen=True)
class CurrentUser:
    id: int
    site_id: str
    username: str
    display_name: str | None
    locale: str
    role: str

    def as_contract(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "locale": self.locale,
            "role": self.role,
        }


def token_from_request(request: Request) -> str | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return request.cookies.get(COOKIE_NAME)


def session_user_id(request: Request) -> int:
    """Checked before any database work, so unauthenticated calls never open a connection."""
    token = token_from_request(request)
    if not token:
        raise ApiError(401, "error.auth.required")
    user_id = read_token(request.app.state.settings.session_secret, token)
    if user_id is None:
        raise ApiError(401, "error.auth.invalid_session")
    return user_id


USER_COLUMNS = "id, site_id, username, display_name, locale, role"


def current_user(
    user_id: Annotated[int, Depends(session_user_id)],
    conn: Annotated[psycopg.Connection[dict[str, Any]], Depends(get_conn)],
) -> CurrentUser:
    row = conn.execute(
        f"SELECT {USER_COLUMNS} FROM app_user WHERE id = %s AND NOT disabled", (user_id,)
    ).fetchone()
    if row is None:
        raise ApiError(401, "error.auth.invalid_session")
    return CurrentUser(**row)


Conn = Annotated[psycopg.Connection[dict[str, Any]], Depends(get_conn)]
User = Annotated[CurrentUser, Depends(current_user)]
