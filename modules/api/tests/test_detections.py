"""The detections stream: frame mapping, backlog and the auth gate (no broker needed)."""

import json
import queue
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from barn_api.app import create_app
from barn_api.routes.detections import detection_events, to_frame
from barn_api.settings import Settings
from barn_contracts.http_models import DetectionFrame

OBS = {
    "schema": "cow.observation.v1",
    "ts": "2026-12-05T10:00:00.000Z",
    "site_id": "site-test",
    "source": "real",
    "cam_id": "cam1",
    "frame_seq": 7,
    "model": {"name": "yolo11n-cow-behaviour", "version": "0.1.0"},
    "latency_ms": 90,
    "tracks": [
        {
            "track_id": 1,
            "class": "cow",
            "bbox": [0.1, 0.2, 0.4, 0.8],
            "det_p": 0.91,
            "zone": None,
            "posture": {"label": "standing", "p": 0.8},
            "behaviour": {"label": "eating", "p": 0.7},
            "cow_id": 4127,
        }
    ],
}


def test_frame_keeps_only_what_the_contract_names():
    frame = to_frame(OBS)
    DetectionFrame.model_validate(frame)
    assert "latency_ms" not in frame
    assert "cow_id" not in frame["tracks"][0]  # identity is not part of the live overlay
    assert frame["tracks"][0]["bbox"] == [0.1, 0.2, 0.4, 0.8]


def _drain(frames: list[bytes]) -> tuple[list[str], MagicMock]:
    q: queue.Queue[bytes] = queue.Queue()
    for f in frames:
        q.put(f)
    client = MagicMock()
    out = detection_events(client, q, heartbeat=0.01)
    events = [next(out) for _ in range(len(frames) + 2)]  # retry line, frames, a heartbeat
    out.close()
    return events, client


def test_events_skip_shadow_and_malformed_messages_and_beat():
    shadow = {**OBS, "shadow": True}
    events, client = _drain([json.dumps(OBS).encode(), b"not json", json.dumps(shadow).encode()])
    assert events[0].startswith("retry:")
    assert sum(e.startswith("event: detections") for e in events) == 1
    assert any(e.startswith("event: heartbeat") for e in events)
    client.loop_stop.assert_called_once()  # closing the stream ends the subscription
    client.disconnect.assert_called_once()


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        site_id="site-test", database_url="", document_store=tmp_path, session_secret="t" * 32
    )
    return TestClient(create_app(settings))


def test_stream_needs_a_session(client):
    resp = client.get("/api/v1/cameras/cam1/detections/stream")
    assert resp.status_code == 401


def test_stream_is_off_without_a_broker(client):
    from barn_api.security import issue_token

    token, _ = issue_token("t" * 32, 1, ttl_seconds=60)
    resp = client.get(
        "/api/v1/cameras/cam1/detections/stream", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 503
    assert resp.json()["key"] == "error.mqtt.unavailable"
