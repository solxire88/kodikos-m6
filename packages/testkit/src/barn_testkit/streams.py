"""Recorded-style message streams for replay tests. All messages are source='sim' and
validate against contracts/ (tests in packages/testkit/tests check that)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def observation_stream(
    n_frames: int = 10,
    start: datetime | None = None,
    fps: float = 2.0,
    site_id: str = "site-dev",
    cam_id: str = "cam1",
) -> Iterator[dict]:
    start = start or datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    for i in range(n_frames):
        yield {
            "schema": "cow.observation.v1",
            "ts": iso(start + timedelta(seconds=i / fps)),
            "site_id": site_id,
            "source": "sim",
            "cam_id": cam_id,
            "frame_seq": i,
            "model": {"name": "cow-behav", "version": "0.0.0-mock"},
            "tracks": [
                {
                    "track_id": 1,
                    "bbox": [0.4, 0.2, 0.55, 0.6],
                    "zone": "feed_alley",
                    "posture": {"label": "standing", "p": 0.9},
                    "behaviour": {"label": "eating", "p": 0.8},
                }
            ],
        }


def reader_stream(
    tags: list[str],
    start: datetime | None = None,
    every_s: int = 5,
    site_id: str = "site-dev",
    reader_id: str = "reader-feed-1",
) -> Iterator[dict]:
    start = start or datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    for i, tag in enumerate(tags):
        yield {
            "schema": "reader.event.v1",
            "ts": iso(start + timedelta(seconds=i * every_s)),
            "site_id": site_id,
            "source": "sim",
            "reader_id": reader_id,
            "antenna": 1 + i % 2,
            "tag_id": tag,
            "tag_type": "uhf_epc",
            "rssi": -60.0,
        }
