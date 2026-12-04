"""A small ByteTrack-style tracker owned by the worker (models are stateless).

Two association passes by IoU: confident detections first, then low-confidence ones against the
tracks still unmatched. Track IDs are per camera and never reused. A track unseen for
`max_age` frames is dropped. No motion model: the box of the last match is used, which is enough
at 2 to 5 fps for slow-moving cattle. The IDs are not cow identities.
"""

from __future__ import annotations

from dataclasses import dataclass

from barn_contracts.model_adapter import Detection

Box = tuple[float, float, float, float]


def iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Track:
    track_id: int
    bbox: Box
    age_unseen: int = 0


@dataclass(frozen=True, slots=True)
class Tracked:
    track_id: int
    detection: Detection


class Tracker:
    def __init__(self, *, iou_min: float = 0.3, high_p: float = 0.5, max_age: int = 5) -> None:
        self.iou_min, self.high_p, self.max_age = iou_min, high_p, max_age
        self._tracks: list[Track] = []
        self._next_id = 1

    def update(self, detections: list[Detection]) -> list[Tracked]:
        """Match this frame's detections to tracks. Returns one entry per detection."""
        assigned: dict[int, Track] = {}  # detection index -> track
        free = list(self._tracks)
        high = [i for i, d in enumerate(detections) if d.det_p >= self.high_p]
        low = [i for i, d in enumerate(detections) if d.det_p < self.high_p]
        for group in (high, low):
            free = self._match(detections, group, free, assigned)

        matched = {id(t) for t in assigned.values()}
        for track in self._tracks:
            if id(track) not in matched:
                track.age_unseen += 1
        self._tracks = [t for t in self._tracks if t.age_unseen <= self.max_age]

        out: list[Tracked] = []
        for i, det in enumerate(detections):
            track = assigned.get(i)
            if track is None:
                track = Track(self._next_id, det.bbox)
                self._next_id += 1
                self._tracks.append(track)
            track.bbox, track.age_unseen = det.bbox, 0
            out.append(Tracked(track.track_id, det))
        return out

    def _match(
        self,
        detections: list[Detection],
        group: list[int],
        free: list[Track],
        assigned: dict[int, Track],
    ) -> list[Track]:
        """Greedy best-IoU-first matching of a group of detections to free tracks."""
        pairs = sorted(
            ((iou(detections[i].bbox, t.bbox), i, n) for i in group for n, t in enumerate(free)),
            reverse=True,
        )
        used_det: set[int] = set()
        used_track: set[int] = set()
        for score, i, n in pairs:
            if score < self.iou_min:
                break
            if i in used_det or n in used_track:
                continue
            used_det.add(i)
            used_track.add(n)
            assigned[i] = free[n]
        return [t for n, t in enumerate(free) if n not in used_track]
