"""clips: metadata and the MP4 bytes of a clip that vision cut around an alert."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from barn_api.auth import Conn, User
from barn_api.clip_store import ClipMissing, open_clip
from barn_api.errors import ApiError
from barn_api.settings import Settings
from barn_contracts.http_models import Clip

router = APIRouter(tags=["clips"])

COLUMNS = "id, cam_id, start_ts, end_ts, alert_id, sha256, retained, path"


def _clip_row(conn: Conn, site_id: str, clip_id: int) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {COLUMNS} FROM clip WHERE site_id = %s AND id = %s", (site_id, clip_id)
    ).fetchone()
    if row is None:
        raise ApiError(404, "clip.not_found")
    return row


@router.get("/clips/{clip_id}", operation_id="getClip", response_model=Clip)
def get_clip(clip_id: int, user: User, conn: Conn) -> dict[str, Any]:
    return _clip_row(conn, user.site_id, clip_id)


@router.get("/clips/{clip_id}/content", operation_id="downloadClip")
def download_clip(
    clip_id: int,
    request: Request,
    user: User,
    conn: Conn,
    range: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    row = _clip_row(conn, user.site_id, clip_id)
    settings: Settings = request.app.state.settings
    try:
        body = open_clip(settings, row["path"], range)
    except ClipMissing as err:
        raise ApiError(404, "clip.content_missing") from err
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(body.size),
        "ETag": f'"{row["sha256"]}"',
        "Cache-Control": "private, max-age=3600",
    }
    status = 200
    if body.size != body.total:
        status = 206
        headers["Content-Range"] = f"bytes {body.start}-{body.start + body.size - 1}/{body.total}"
    return StreamingResponse(
        body.chunks, status_code=status, media_type="video/mp4", headers=headers
    )
