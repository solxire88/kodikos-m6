"""Who is behind a tag or a wearable at a given time (cfg_v_tag_cow, cfg_v_device_cow)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from barn_ingest.repository import Directory, ReaderZone, Validity


class Identity:
    def __init__(self, directory: Directory) -> None:
        self._tags = _index(directory.tags)
        self._devices = _index(directory.devices)
        self.reader_zones: dict[str, ReaderZone] = {z.reader_id: z for z in directory.reader_zones}

    def tag_cow(self, tag_id: str, ts: datetime) -> str | None:
        """Cow wearing this tag at ts, or None for an unknown or unassigned tag."""
        return _lookup(self._tags, tag_id, ts)

    def device_cow(self, device_id: str, ts: datetime) -> str | None:
        return _lookup(self._devices, device_id, ts)


def _index(rows: list[Validity]) -> dict[str, list[Validity]]:
    out: dict[str, list[Validity]] = defaultdict(list)
    for row in rows:
        out[row.key].append(row)
    return dict(out)


def _lookup(index: dict[str, list[Validity]], key: str, ts: datetime) -> str | None:
    for row in index.get(key, ()):
        if row.valid_from <= ts and (row.valid_to is None or ts < row.valid_to):
            return row.cow_id
    return None
