"""detections: the live view's cow boxes, relayed from the vision worker's MQTT messages.

Vision publishes `cow.observation.v1` on `barn/{site}/cam/{cam_id}/obs/v1`. Browsers cannot
speak to the broker, so each open stream here holds its own short-lived MQTT subscription and
forwards every frame as an SSE `detections` event. Nothing is stored; a frame the client is too
slow for is dropped, because only the latest picture of the barn matters.
"""

from __future__ import annotations

import contextlib
import json
import queue
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Any

import paho.mqtt.client as mqtt
from fastapi import APIRouter, Depends, Path, Request
from fastapi.responses import StreamingResponse

from barn_api.auth import session_user_id
from barn_api.errors import ApiError
from barn_api.routes.alerts import HEARTBEAT_SECONDS, sse
from barn_api.settings import Settings

router = APIRouter(tags=["system"])

BACKLOG = 8  # frames held for a slow client before the oldest is dropped
CONNECT_TIMEOUT = 5.0


def to_frame(payload: dict[str, Any]) -> dict[str, Any]:
    """The `DetectionFrame` for one `cow.observation.v1` message."""
    return {
        "cam_id": payload["cam_id"],
        "frame_seq": payload["frame_seq"],
        "ts": payload["ts"],
        "model": {"name": payload["model"]["name"], "version": payload["model"]["version"]},
        "tracks": [
            {
                k: t[k]
                for k in ("track_id", "bbox", "det_p", "zone", "posture", "behaviour")
                if k in t
            }
            for t in payload["tracks"]
        ],
    }


def _subscribe(settings: Settings, topic: str) -> tuple[mqtt.Client, queue.Queue[bytes]]:
    frames: queue.Queue[bytes] = queue.Queue(maxsize=BACKLOG)
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id=f"api-det-{uuid.uuid4().hex[:12]}"
    )
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def on_connect(c: mqtt.Client, *_: Any) -> None:  # also after a reconnect
        c.subscribe(topic, qos=0)

    def on_message(_c: mqtt.Client, _u: Any, msg: mqtt.MQTTMessage) -> None:
        while True:
            try:
                frames.put_nowait(msg.payload)
                return
            except queue.Full:
                with contextlib.suppress(queue.Empty):
                    frames.get_nowait()

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=30)
    client.loop_start()
    return client, frames


def detection_events(
    client: mqtt.Client, frames: queue.Queue[bytes], heartbeat: float = HEARTBEAT_SECONDS
) -> Iterator[str]:
    """Forward frames as SSE. Runs in a worker thread; closing it ends the subscription."""
    try:
        yield "retry: 3000\n\n"
        while True:
            try:
                raw = frames.get(timeout=heartbeat)
            except queue.Empty:
                yield sse("heartbeat", {"ts": datetime.now(UTC).isoformat()})
                continue
            try:
                payload = json.loads(raw)
                if payload.get("shadow"):
                    continue
                yield sse("detections", to_frame(payload))
            except (ValueError, KeyError, TypeError):
                continue  # a malformed message must not end the live view
    finally:
        client.loop_stop()
        client.disconnect()


@router.get("/cameras/{cam_id}/detections/stream", operation_id="streamDetections")
def stream_detections(
    request: Request,
    cam_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
    _user_id: Annotated[int, Depends(session_user_id)],
) -> StreamingResponse:
    """SSE: event `detections` (a `DetectionFrame` per frame), `heartbeat` every 15 s."""
    settings: Settings = request.app.state.settings
    if not settings.mqtt_host:
        raise ApiError(503, "error.mqtt.unavailable")
    topic = f"barn/{settings.site_id}/cam/{cam_id}/obs/v1"
    try:
        client, frames = _subscribe(settings, topic)
    except OSError as exc:
        raise ApiError(503, "error.mqtt.unavailable") from exc
    return StreamingResponse(
        detection_events(client, frames),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
