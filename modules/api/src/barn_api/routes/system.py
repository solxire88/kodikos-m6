"""system: component and device status, data gaps."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from barn_api.auth import Conn, User
from barn_api.system import gaps_between, system_status
from barn_contracts.http_models import DataGap, SystemStatus

router = APIRouter(tags=["system"])

DEFAULT_GAP_WINDOW = timedelta(days=7)


@router.get("/system/status", operation_id="getSystemStatus", response_model=SystemStatus)
def get_system_status(request: Request, user: User, conn: Conn) -> dict[str, Any]:
    return system_status(
        conn, user.site_id, datetime.now(UTC), request.app.state.settings.document_store
    )


@router.get("/system/gaps", operation_id="listDataGaps", response_model=list[DataGap])
def list_gaps(
    user: User,
    conn: Conn,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
) -> list[dict[str, Any]]:
    """Gaps overlapping the window; the last 7 days when `from` is not given."""
    start = from_ or datetime.now(UTC) - DEFAULT_GAP_WINDOW
    return gaps_between(conn, user.site_id, start, to)
