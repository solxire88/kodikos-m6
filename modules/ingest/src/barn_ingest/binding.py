"""Identity binding rule (brief 3.3).

On a tag read at reader R at time t, the candidates are the tracks of R's camera whose bbox
centre is inside R's zone ROI in a frame within ±bind_window of t. Exactly one candidate:
the track is bound to the tag's cow. Zero or several: nothing is bound, and the read stays
the only evidence (reader_event.cow_id).

Frames are held for hold_s of event time before they are written, so a read that arrives a
little after a frame can still label it. A bound track keeps its cow for the life of the
track; id_confidence halves every half_life_s away from the read. Unbound tracks are written
as unresolved with confidence 0: unattributed, never guessed.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from barn_ingest.repository import ReaderZone


@dataclass
class HeldFrame:
    ts: datetime
    cam_id: str
    rows: list[dict[str, Any]]
    arrived: datetime | None  # wall clock, live mode only


@dataclass
class PendingRead:
    ts: datetime
    zone: ReaderZone
    cow_id: str
    arrived: datetime | None


@dataclass
class Binding:
    cow_id: str
    ts: datetime  # time of the read that made it
    reader_id: str


@dataclass
class BindStats:
    bound: int = 0
    ambiguous: int = 0  # several candidate tracks
    no_track: int = 0  # no track in the ROI (or the camera is silent)
    rebound: int = 0  # a track or a cow moved to a new binding


@dataclass
class Binder:
    window_s: float = 2.0
    hold_s: float = 5.0
    half_life_s: float = 300.0
    track_ttl_s: float = 600.0  # forget a binding when its track has not been seen this long
    stats: BindStats = field(default_factory=BindStats)

    def __post_init__(self) -> None:
        self._window = timedelta(seconds=self.window_s)
        self._hold = timedelta(seconds=self.hold_s)
        self._held: dict[str, list[HeldFrame]] = {}
        self._history: dict[str, deque[tuple[datetime, int, float, float]]] = {}
        self._watermark: dict[str, datetime] = {}
        self._pending: list[PendingRead] = []
        self.bindings: dict[tuple[str, int], Binding] = {}
        self._last_seen: dict[tuple[str, int], datetime] = {}

    # ------------------------------------------------------------------ input
    def add_frame(self, frame: HeldFrame) -> None:
        cam = frame.cam_id
        self._held.setdefault(cam, []).append(frame)
        hist = self._history.setdefault(cam, deque())
        for row in frame.rows:
            x1, y1, x2, y2 = row["bbox"]
            hist.append((frame.ts, row["track_id"], (x1 + x2) / 2, (y1 + y2) / 2))
            key = (cam, row["track_id"])
            if frame.ts > self._last_seen.get(key, frame.ts - self._window):
                self._last_seen[key] = frame.ts
        if frame.ts > self._watermark.get(cam, frame.ts - self._window):
            self._watermark[cam] = frame.ts

    def add_read(
        self, ts: datetime, zone: ReaderZone, cow_id: str, arrived: datetime | None
    ) -> None:
        self._pending.append(PendingRead(ts, zone, cow_id, arrived))

    # ------------------------------------------------------------------ output
    def release(self, wall: datetime | None, force: bool = False) -> list[dict[str, Any]]:
        """Decide the reads that can be decided, then return the frames' rows that are due."""
        still: list[PendingRead] = []
        for read in sorted(self._pending, key=lambda r: r.ts):
            mark = self._watermark.get(read.zone.cam_id)
            ready = force or (mark is not None and mark >= read.ts + self._window)
            if not ready and wall is not None and read.arrived is not None:
                ready = wall - read.arrived >= self._hold  # camera late or silent
            if ready:
                self._decide(read)
            else:
                still.append(read)
        self._pending = still

        out: list[dict[str, Any]] = []
        for cam, frames in self._held.items():
            mark = self._watermark[cam]
            keep: list[HeldFrame] = []
            for f in frames:
                due = force or f.ts <= mark - self._hold
                if not due and wall is not None and f.arrived is not None:
                    due = wall - f.arrived >= 2 * self._hold
                if due:
                    out.extend(self._label(f))
                else:
                    keep.append(f)
            self._held[cam] = keep
            self._prune(cam, mark)
        return out

    def held(self) -> int:
        return sum(len(f) for f in self._held.values()) + len(self._pending)

    # ------------------------------------------------------------------ internals
    def _decide(self, read: PendingRead) -> None:
        zone = read.zone
        lo, hi = read.ts - self._window, read.ts + self._window
        candidates = {
            track
            for ts, track, cx, cy in self._history.get(zone.cam_id, ())
            if lo <= ts <= hi and inside(cx, cy, zone.roi)
        }
        if len(candidates) != 1:
            if candidates:
                self.stats.ambiguous += 1
            else:
                self.stats.no_track += 1
            return
        key = (zone.cam_id, candidates.pop())
        for other, b in list(self.bindings.items()):
            if b.cow_id == read.cow_id and other != key:
                del self.bindings[other]  # a cow is in one place at a time
                self.stats.rebound += 1
        old = self.bindings.get(key)
        if old is not None and old.cow_id != read.cow_id:
            self.stats.rebound += 1  # track ID switch or a wrong earlier binding
        if old is None or old.cow_id != read.cow_id or read.ts >= old.ts:
            self.bindings[key] = Binding(read.cow_id, read.ts, zone.reader_id)
        self.stats.bound += 1

    def _label(self, frame: HeldFrame) -> list[dict[str, Any]]:
        for row in frame.rows:
            b = self.bindings.get((frame.cam_id, row["track_id"]))
            if b is not None:
                age = abs((frame.ts - b.ts).total_seconds())
                row["cow_id"] = b.cow_id
                row["id_method"] = "rfid_bound"
                row["id_confidence"] = round(0.5 ** (age / self.half_life_s), 4)
            elif row.get("id_method") in ("reid", "manual") and row.get("cow_id"):
                pass  # identity asserted upstream; kept as sent
            else:
                row["cow_id"] = None
                row["id_method"] = "unresolved"
                row["id_confidence"] = 0.0
        return frame.rows

    def _prune(self, cam: str, mark: datetime) -> None:
        hist = self._history.get(cam)
        horizon = mark - self._hold - 2 * self._window
        while hist and hist[0][0] < horizon:
            hist.popleft()
        stale = mark - timedelta(seconds=self.track_ttl_s)
        for key in [k for k, seen in self._last_seen.items() if k[0] == cam and seen < stale]:
            del self._last_seen[key]
            self.bindings.pop(key, None)


def inside(x: float, y: float, polygon: list[list[float]]) -> bool:
    """Ray casting; points on the boundary may land either side."""
    hit = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit
