"""Merge the raw reads of one tag pass into one `reader.event.v1` with `read_count`.

A reader sees the same tag many times a second while a cow stands in its field. Reads of the
same (antenna, tag) closer together than `window_s` form one group. A group closes when no read
arrived for `window_s`, or when it has lasted `max_span_s` (a cow that stays at the feed rail
yields one event every `max_span_s`, which keeps dwell time visible). The event carries the time
of the first read and the strongest RSSI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from barn_edge_devices.adapter import RawRead


@dataclass
class _Group:
    first: RawRead
    last_ts: datetime
    count: int
    best_rssi: float


@dataclass(frozen=True, slots=True)
class Merged:
    ts: datetime
    tag_id: str
    tag_type: str
    antenna: int
    rssi: float
    read_count: int


class Deduper:
    def __init__(self, window_s: float = 2.0, max_span_s: float = 10.0) -> None:
        self.window_s, self.max_span_s = window_s, max_span_s
        self._groups: dict[tuple[int, str], _Group] = {}

    def add(self, read: RawRead) -> list[Merged]:
        """Add a read. Returns a group this read closed (it was too old to extend), if any."""
        key = (read.antenna, read.tag_id)
        done: list[Merged] = []
        group = self._groups.get(key)
        if group and (read.ts - group.last_ts).total_seconds() >= self.window_s:
            done.append(self._close(self._groups.pop(key)))
            group = None
        if group and (read.ts - group.first.ts).total_seconds() >= self.max_span_s:
            done.append(self._close(self._groups.pop(key)))
            group = None
        if group is None:
            self._groups[key] = _Group(read, read.ts, 1, read.rssi)
        else:
            group.last_ts = read.ts
            group.count += 1
            group.best_rssi = max(group.best_rssi, read.rssi)
        return done

    def flush(self, now: datetime) -> list[Merged]:
        """Close every group that has been quiet for `window_s`."""
        quiet = [
            k for k, g in self._groups.items() if (now - g.last_ts).total_seconds() >= self.window_s
        ]
        return [self._close(self._groups.pop(k)) for k in quiet]

    def flush_all(self) -> list[Merged]:
        return [self._close(g) for g in [self._groups.pop(k) for k in list(self._groups)]]

    @staticmethod
    def _close(g: _Group) -> Merged:
        r = g.first
        return Merged(r.ts, r.tag_id, r.tag_type, r.antenna, g.best_rssi, g.count)
