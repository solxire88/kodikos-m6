"""Message builders and a wired-up pipeline for tests. Everything is source='sim'."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_ingest.config import Settings
from barn_ingest.pipeline import Ingestor
from barn_ingest.repository import Directory, MemoryRepository, ReaderZone, Validity
from barn_testkit.herd import sample_herd
from barn_testkit.streams import iso

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)
HERD = sample_herd(40, seed=42)
FEED_ROI = [[0.0, 0.0], [1.0, 0.0], [1.0, 0.45], [0.0, 0.45]]
GATE_ROI = [[0.7, 0.5], [1.0, 0.5], [1.0, 1.0], [0.7, 1.0]]
IN_GATE = [0.8, 0.6, 0.9, 0.9]
IN_FEED = [0.4, 0.1, 0.45, 0.4]
OUTSIDE = [0.1, 0.6, 0.2, 0.9]


def directory(**overrides: Any) -> Directory:
    base = {
        "tags": [Validity(c.uhf_tag, c.cow_id, LONG_AGO, None) for c in HERD],
        "devices": [Validity(f"wear-{c.cow_id}", c.cow_id, LONG_AGO, None) for c in HERD],
        "reader_zones": [
            ReaderZone("reader-feed-1", "cam1", "feed_alley", FEED_ROI),
            ReaderZone("reader-gate-1", "cam1", "gate", GATE_ROI),
        ],
    }
    return Directory(**{**base, **overrides})


def pipeline(**settings: Any) -> tuple[Ingestor, MemoryRepository]:
    repo = MemoryRepository(directory())
    return Ingestor(Settings(**settings), repo), repo


def send(ing: Ingestor, topic: str, payload: dict, received: datetime | None = None) -> bool:
    return ing.handle(topic, json.dumps(payload).encode(), received)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def read(seconds: float, cow_index: int = 0, reader: str = "reader-gate-1", **kw: Any):
    payload = {
        "schema": "reader.event.v1", "ts": iso(at(seconds)), "site_id": "site-dev",
        "source": "sim", "reader_id": reader, "antenna": 1,
        "tag_id": HERD[cow_index].uhf_tag, "tag_type": "uhf_epc", "rssi": -55.0, **kw,
    }  # fmt: skip
    return f"barn/site-dev/reader/{reader}/read/v1", payload


def frame(seconds: float, tracks: list[tuple[int, list[float]]], seq: int = 0, **kw: Any):
    payload = {
        "schema": "cow.observation.v1", "ts": iso(at(seconds)), "site_id": "site-dev",
        "source": "sim", "cam_id": "cam1", "frame_seq": seq,
        "model": {"name": "cow-behav", "version": "0.0.0-mock"},
        "tracks": [
            {"track_id": tid, "bbox": bbox, "zone": None,
             "posture": {"label": "standing", "p": 0.9},
             "behaviour": {"label": "walking", "p": 0.8}}
            for tid, bbox in tracks
        ],
        **kw,
    }  # fmt: skip
    return "barn/site-dev/cam/cam1/obs/v1", payload


def frames(start: float, end: float, tracks, fps: float = 2.0, seq0: int = 0):
    n = int((end - start) * fps)
    return [frame(start + i / fps, tracks, seq=seq0 + i) for i in range(n + 1)]


def status(seconds: float, device: str = "reader-gate-1", state: str = "online", **kw: Any):
    kind = "reader" if device.startswith("reader") else "wearable"
    payload = {
        "schema": "device.status.v1", "ts": iso(at(seconds)), "site_id": "site-dev",
        "source": "sim", "device_id": device, "device_kind": kind, "status": state,
        "heartbeat_interval_s": 30, **kw,
    }  # fmt: skip
    segment = "reader" if kind == "reader" else "device"
    return f"barn/site-dev/{segment}/{device}/status/v1", payload


def reading(seconds: float, device: str, metrics: list[tuple[str, float, str]], **kw: Any):
    payload = {
        "schema": "sensor.reading.v1", "ts": iso(at(seconds)), "site_id": "site-dev",
        "source": "sim", "device_id": device, "device_kind": "wearable",
        "readings": [{"metric": m, "value": v, "unit": u} for m, v, u in metrics], **kw,
    }  # fmt: skip
    return f"barn/site-dev/device/{device}/reading/v1", payload


def health(seconds: float, component: str, state: str = "ok"):
    payload = {
        "schema": "system.health.v1", "ts": iso(at(seconds)), "site_id": "site-dev",
        "source": "sim", "component": component, "status": state,
    }  # fmt: skip
    return f"barn/site-dev/health/{component}/v1", payload


def track_rows(repo: MemoryRepository, track_id: int) -> list[dict]:
    return [r for r in repo.rows["track_obs"] if r["track_id"] == track_id]
