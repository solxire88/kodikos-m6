"""auth: login, logout, current user and preferences."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request, Response

from barn_api.auth import COOKIE_NAME, USER_COLUMNS, Conn, CurrentUser
from barn_api.auth import User as AuthUser
from barn_api.db import audit
from barn_api.errors import ApiError
from barn_api.security import DUMMY_HASH, issue_token, verify_password
from barn_contracts.http_models import LoginRequest, Session, User, UserPreferences

router = APIRouter(tags=["auth"])


@router.post("/auth/login", operation_id="login", response_model=Session)
def login(body: LoginRequest, request: Request, response: Response, conn: Conn) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {USER_COLUMNS}, password_hash, disabled FROM app_user WHERE username = %s",
        (body.username,),
    ).fetchone()
    password = body.password.get_secret_value()
    stored = row["password_hash"] if row else DUMMY_HASH
    if not verify_password(password, stored) or row is None or row["disabled"]:
        raise ApiError(401, "error.auth.invalid_credentials")

    settings = request.app.state.settings
    ttl = settings.session_ttl_hours * 3600
    token, exp = issue_token(settings.session_secret, row["id"], ttl)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=ttl,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api",
    )
    audit(
        conn,
        site_id=row["site_id"],
        user_id=row["id"],
        action="auth.login",
        entity_type="user",
        entity_id=row["id"],
    )
    conn.commit()
    user = CurrentUser(
        **{k: row[k] for k in ("id", "site_id", "username", "display_name", "locale", "role")}
    )
    return {
        "token": token,
        "expires_at": datetime.fromtimestamp(exp, UTC),
        "user": user.as_contract(),
    }


@router.post("/auth/logout", operation_id="logout", status_code=204)
def logout(user: AuthUser, conn: Conn) -> Response:
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="auth.logout",
        entity_type="user",
        entity_id=user.id,
    )
    conn.commit()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, path="/api")
    return response


@router.get("/auth/me", operation_id="getMe", response_model=User)
def get_me(user: AuthUser) -> dict[str, Any]:
    return user.as_contract()


@router.patch("/auth/me", operation_id="updateMe", response_model=User)
def update_me(body: UserPreferences, user: AuthUser, conn: Conn) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True, mode="json")
    if changes:
        row = conn.execute(
            "UPDATE app_user SET locale = COALESCE(%(locale)s, locale),"
            " display_name = COALESCE(%(display_name)s, display_name)"
            f" WHERE id = %(id)s RETURNING {USER_COLUMNS}",
            {
                "locale": changes.get("locale"),
                "display_name": changes.get("display_name"),
                "id": user.id,
            },
        ).fetchone()
        audit(
            conn,
            site_id=user.site_id,
            user_id=user.id,
            action="user.update_preferences",
            entity_type="user",
            entity_id=user.id,
            details=changes,
        )
        conn.commit()
        return CurrentUser(**row).as_contract()
    return user.as_contract()
