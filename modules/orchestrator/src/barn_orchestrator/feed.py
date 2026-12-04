"""Feed the orchestrator real observations from `track_obs` (ingest writes it, we may read it).

Vision publishes one `cow.observation.v1` per frame; ingest stores one `track_obs` row per
track. This rebuilds the per-frame observations from the rows and passes them to
`Orchestrator.record_observation`, so model health, drift and shadow comparison work on what the
cameras produced instead of on demo data. The orchestrator is not an MQTT subscriber of the
observation topic in the contract, and does not need to be.

Memory holds the newest `keep` observations per model (about three hours at 2 fps), so a health
window longer than that only sees what is kept. A restart reloads the last `lookback`.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import psycopg
from psycopg.rows import dict_row

from barn_orchestrator.registry import RegistryError

if TYPE_CHECKING:
    from barn_orchestrator.service import Orchestrator

log = logging.getLogger(__name__)

POLL_SECONDS = 10.0
RECONNECT_SECONDS = (1.0, 2.0, 5.0, 10.0, 30.0)
COLUMNS = (
    "ts, ingest_ts, source, cam_id, frame_seq, track_id, model_name, model_version, shadow,"
    " bbox, det_p, zone, posture, posture_p, behaviour, behaviour_p, cow_id, id_method,"
    " id_confidence"
)
QUERY = f"""
SELECT {COLUMNS} FROM track_obs
WHERE site_id = %s AND ingest_ts > %s
ORDER BY ingest_ts, ts, frame_seq
LIMIT %s
"""


def _track(row: dict[str, Any]) -> dict[str, Any]:
    track: dict[str, Any] = {
        "track_id": row["track_id"],
        "bbox": [float(v) for v in row["bbox"]],
        "posture": {"label": row["posture"] or "unknown", "p": float(row["posture_p"] or 0)},
        "behaviour": {"label": row["behaviour"] or "none", "p": float(row["behaviour_p"] or 0)},
    }
    if row["det_p"] is not None:
        track["det_p"] = float(row["det_p"])
    if row["zone"] is not None:
        track["zone"] = row["zone"]
    if row["cow_id"] is not None:
        track["cow_id"] = row["cow_id"]
        track["id_method"] = row["id_method"]
        track["id_confidence"] = float(row["id_confidence"])
    return track


def observations_from_rows(site_id: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group track rows into frames. A frame is (camera, model, frame number, time, shadow)."""
    frames: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        key = (
            row["cam_id"],
            row["model_name"],
            row["model_version"],
            row["frame_seq"],
            row["ts"],
            row["shadow"],
        )
        frame = frames.get(key)
        if frame is None:
            frame = frames[key] = {
                "schema": "cow.observation.v1",
                "ts": row["ts"].astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "site_id": site_id,
                "source": row["source"],
                "cam_id": row["cam_id"],
                "frame_seq": row["frame_seq"],
                "model": {"name": row["model_name"], "version": row["model_version"]},
                "shadow": row["shadow"],
                "tracks": [],
            }
        frame["tracks"].append(_track(row))
    return list(frames.values())


class TrackObsFeed:
    def __init__(
        self,
        database_url: str,
        site_id: str,
        orch: Orchestrator,
        *,
        lookback: timedelta = timedelta(hours=1),
        overlap: timedelta = timedelta(seconds=10),
        batch: int = 20000,
        keep: int = 20000,
    ) -> None:
        self.database_url, self.site_id, self.orch = database_url, site_id, orch
        self.cursor = datetime.now(UTC) - lookback
        self.overlap, self.batch, self.keep = overlap, batch, keep
        # A transaction that commits late can carry an older ingest_ts than the cursor, so each
        # poll looks back `overlap` and skips what it has already taken.
        self._seen: deque[tuple[Any, ...]] = deque(maxlen=200_000)
        self._seen_set: set[tuple[Any, ...]] = set()
        self.recorded = 0
        self.refused = 0
        self.invalid = 0

    def _new(self, row: dict[str, Any]) -> bool:
        key = (
            row["cam_id"], row["model_name"], row["model_version"],
            row["frame_seq"], row["ts"], row["track_id"],
        )  # fmt: skip
        if key in self._seen_set:
            return False
        if len(self._seen) == self._seen.maxlen:
            self._seen_set.discard(self._seen[0])
        self._seen.append(key)
        self._seen_set.add(key)
        return True

    def poll(self, conn: psycopg.Connection[Any]) -> int:
        """Take every new row, record the frames. Returns how many frames were recorded."""
        total = 0
        while True:
            rows = conn.execute(
                QUERY, (self.site_id, self.cursor - self.overlap, self.batch)
            ).fetchall()
            fresh = [r for r in rows if self._new(r)]
            if rows:
                self.cursor = max(self.cursor, rows[-1]["ingest_ts"])
            total += self._record(observations_from_rows(self.site_id, fresh))
            if len(rows) < self.batch:
                return total

    def _record(self, frames: list[dict[str, Any]]) -> int:
        taken = 0
        with self.orch.lock:
            for obs in frames:
                try:
                    ok = self.orch.record_observation(obs)
                except RegistryError:
                    self.invalid += 1
                    continue
                if ok:
                    taken += 1
                else:
                    self.refused += 1  # a model that is not registered or not running
            for items in self.orch.observations.values():
                if len(items) > self.keep:
                    del items[: len(items) - self.keep]
        self.recorded += taken
        return taken


def feed_observations(
    database_url: str,
    site_id: str,
    orch: Orchestrator,
    stop: threading.Event,
    poll_seconds: float = POLL_SECONDS,
) -> None:
    """Poll `track_obs` until `stop`, reconnecting when the database goes away."""
    feed = TrackObsFeed(database_url, site_id, orch)
    failures = 0
    while not stop.is_set():
        try:
            with psycopg.connect(
                database_url, autocommit=True, connect_timeout=5, row_factory=dict_row
            ) as conn:
                failures = 0
                while not stop.is_set():
                    n = feed.poll(conn)
                    if n:
                        log.info("recorded %d frames from track_obs", n)
                    stop.wait(poll_seconds)
        except psycopg.Error:
            delay = RECONNECT_SECONDS[min(failures, len(RECONNECT_SECONDS) - 1)]
            failures += 1
            log.exception("observation feed lost the database; retrying in %.0f s", delay)
            stop.wait(delay)
