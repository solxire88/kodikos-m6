"""Storage behind one interface: Postgres for real, memory for tests.

Every time-series insert is ON CONFLICT DO NOTHING on the table's unique key
(modules/db migrations), so MQTT redelivery never creates duplicates.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

TABLES = ("reader_event", "track_obs", "sensor_reading", "device_status", "system_health",
          "sim_truth")  # fmt: skip

COLUMNS: dict[str, tuple[str, ...]] = {
    "reader_event": ("site_id", "ts", "source", "reader_id", "antenna", "tag_id", "tag_type",
                     "rssi", "read_count", "seq", "cow_id"),
    "track_obs": ("site_id", "ts", "source", "cam_id", "frame_seq", "track_id", "model_name",
                  "model_version", "shadow", "bbox", "det_p", "zone", "posture", "posture_p",
                  "behaviour", "behaviour_p", "cow_id", "id_method", "id_confidence"),
    "sensor_reading": ("site_id", "ts", "source", "device_id", "cow_id", "metric", "value",
                       "unit", "window_s", "quality", "plausible"),
    "device_status": ("site_id", "ts", "source", "device_id", "device_kind", "status",
                      "last_will", "battery_pct", "clock_skew_ms", "details"),
    "system_health": ("site_id", "ts", "source", "component", "status", "version", "checks"),
    "sim_truth": ("site_id", "ts", "scenario_id", "kind", "cow_id", "payload"),
}  # fmt: skip

# Unique keys from the migrations; the memory repository uses them to mimic ON CONFLICT.
UNIQUE: dict[str, tuple[str, ...]] = {
    "reader_event": ("site_id", "reader_id", "tag_id", "antenna", "ts"),
    "track_obs": ("site_id", "cam_id", "model_name", "model_version", "frame_seq", "track_id",
                  "ts"),
    "sensor_reading": ("site_id", "device_id", "metric", "ts"),
    "device_status": ("site_id", "device_id", "ts"),
    "system_health": ("site_id", "component", "ts"),
    "sim_truth": (),  # no unique key in the DB contract; ingest de-duplicates in memory
}  # fmt: skip

JSON_COLUMNS = {"details", "checks", "payload"}

# Postgres type of each column, for the unnest() arrays. bbox (real[4]) and the jsonb
# columns travel as text and are cast in the SELECT, because unnest flattens nested arrays.
TYPES: dict[str, str] = {
    "site_id": "text", "ts": "timestamptz", "source": "text", "reader_id": "text",
    "antenna": "smallint", "tag_id": "text", "tag_type": "text", "rssi": "real",
    "read_count": "integer", "seq": "bigint", "cow_id": "text", "cam_id": "text",
    "frame_seq": "bigint", "track_id": "integer", "model_name": "text", "model_version": "text",
    "shadow": "boolean", "bbox": "text", "det_p": "real", "zone": "text", "posture": "text",
    "posture_p": "real", "behaviour": "text", "behaviour_p": "real", "id_method": "text",
    "id_confidence": "real", "device_id": "text", "metric": "text", "value": "double precision",
    "unit": "text", "window_s": "integer", "quality": "text", "plausible": "boolean",
    "device_kind": "text", "status": "text", "last_will": "boolean", "battery_pct": "real",
    "clock_skew_ms": "integer", "details": "text", "component": "text", "version": "text",
    "checks": "text", "scenario_id": "text", "kind": "text", "payload": "text",
}  # fmt: skip
CASTS = {"bbox": "real[]", "details": "jsonb", "checks": "jsonb", "payload": "jsonb"}


def _unnest_insert(table: str) -> str:
    cols = COLUMNS[table]
    arrays = ", ".join(f"%s::{TYPES[c]}[]" for c in cols)
    select = ", ".join(f"u.{c}::{CASTS[c]}" if c in CASTS else f"u.{c}" for c in cols)
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) SELECT {select}"
        f" FROM unnest({arrays}) AS u({', '.join(cols)})"
    )
    return sql + (" ON CONFLICT DO NOTHING" if UNIQUE[table] else "")


@dataclass(frozen=True)
class Validity:
    key: str  # tag_id or device_id
    cow_id: str
    valid_from: datetime
    valid_to: datetime | None


@dataclass(frozen=True)
class ReaderZone:
    reader_id: str
    cam_id: str
    zone: str
    roi: list[list[float]]  # normalised polygon [[x, y], ...]


@dataclass(frozen=True)
class Directory:
    """Configuration ingest needs: tag and wearable assignments, reader-to-zone binding."""

    tags: list[Validity] = field(default_factory=list)
    devices: list[Validity] = field(default_factory=list)
    reader_zones: list[ReaderZone] = field(default_factory=list)


class Repository(Protocol):
    def insert(self, table: str, rows: list[dict[str, Any]]) -> int: ...
    def open_gap(self, site_id: str, scope: str, from_ts: datetime, reason_key: str,
                 reason_params: dict) -> int: ...  # fmt: skip
    def close_gap(self, gap_id: int, to_ts: datetime) -> None: ...
    def open_gaps(self, site_id: str) -> dict[str, tuple[int, datetime]]: ...
    def load_directory(self, site_id: str) -> Directory: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def savepoint(self) -> contextlib.AbstractContextManager: ...
    def is_transient(self, exc: BaseException) -> bool: ...


FLOAT_TYPES = {"real", "double precision"}
INT_TYPES = {"smallint", "integer", "bigint"}


class MemoryRepository:
    """In-memory stand-in with the same idempotency behaviour as the database."""

    def __init__(self, directory: Directory | None = None) -> None:
        self.rows: dict[str, list[dict[str, Any]]] = {t: [] for t in TABLES}
        self._keys: dict[str, set[tuple]] = {t: set() for t in TABLES}
        self.gaps: dict[int, dict[str, Any]] = {}
        self.directory = directory or Directory()
        self.commits = 0

    def insert(self, table: str, rows: list[dict[str, Any]]) -> int:
        added = 0
        for row in rows:
            key_cols = UNIQUE[table]
            if key_cols:
                key = tuple(row[c] for c in key_cols)
                if key in self._keys[table]:
                    continue
                self._keys[table].add(key)
            self.rows[table].append(row)
            added += 1
        return added

    def open_gap(self, site_id, scope, from_ts, reason_key, reason_params) -> int:
        gap_id = len(self.gaps) + 1
        self.gaps[gap_id] = {"site_id": site_id, "scope": scope, "from_ts": from_ts,
                             "to_ts": None, "reason_key": reason_key,
                             "reason_params": reason_params}  # fmt: skip
        return gap_id

    def close_gap(self, gap_id: int, to_ts: datetime) -> None:
        gap = self.gaps[gap_id]
        gap["to_ts"] = max(to_ts, gap["from_ts"])

    def open_gaps(self, site_id: str) -> dict[str, tuple[int, datetime]]:
        return {g["scope"]: (i, g["from_ts"]) for i, g in self.gaps.items()
                if g["site_id"] == site_id and g["to_ts"] is None}  # fmt: skip

    def load_directory(self, site_id: str) -> Directory:
        return self.directory

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        pass

    @contextlib.contextmanager
    def savepoint(self) -> Iterator[None]:
        yield

    def is_transient(self, exc: BaseException) -> bool:
        return isinstance(exc, ConnectionError)


class PgRepository:
    """psycopg 3. One connection; the caller commits after each flush."""

    def __init__(self, url: str, role: str | None = None) -> None:
        self._url = url
        self._role = role
        self._sql = {t: _unnest_insert(t) for t in COLUMNS}
        self._connect()

    def _connect(self) -> None:
        import psycopg

        self._conn = psycopg.connect(self._url)
        if self._role:  # tests: prove the barn_ingest grants are enough
            self._conn.execute(f"SET ROLE {self._role}")

    def insert(self, table: str, rows: list[dict[str, Any]]) -> int:
        """One statement per batch: column arrays through unnest(). Row-by-row inserts into
        hypertables cost ~80 µs each server-side; this is about 20x faster."""
        if not rows:
            return 0
        columns = []
        for col in COLUMNS[table]:
            values = [r[col] for r in rows]
            if TYPES[col] in FLOAT_TYPES:  # JSON gives 38 and 38.5; arrays need one type
                values = [None if v is None else float(v) for v in values]
            elif TYPES[col] in INT_TYPES:
                values = [None if v is None else int(v) for v in values]
            elif col in JSON_COLUMNS:
                values = [json.dumps(v, separators=(",", ":")) for v in values]
            elif col == "bbox":
                values = ["{" + ",".join(repr(float(x)) for x in v) + "}" for v in values]
            columns.append(values)
        with self._conn.cursor() as cur:
            cur.execute(self._sql[table], columns)
            return max(cur.rowcount, 0)

    def open_gap(self, site_id, scope, from_ts, reason_key, reason_params) -> int:
        row = self._conn.execute(
            "INSERT INTO data_gap (site_id, scope, from_ts, reason_key, reason_params)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (site_id, scope, from_ts, reason_key, json.dumps(reason_params)),
        ).fetchone()
        return int(row[0])

    def close_gap(self, gap_id: int, to_ts: datetime) -> None:
        self._conn.execute(
            "UPDATE data_gap SET to_ts = greatest(%s, from_ts) WHERE id = %s AND to_ts IS NULL",
            (to_ts, gap_id),
        )

    def open_gaps(self, site_id: str) -> dict[str, tuple[int, datetime]]:
        rows = self._conn.execute(
            "SELECT scope, id, from_ts FROM data_gap WHERE site_id = %s AND to_ts IS NULL",
            (site_id,),
        ).fetchall()
        return {scope: (gap_id, from_ts) for scope, gap_id, from_ts in rows}

    def load_directory(self, site_id: str) -> Directory:
        tags = self._conn.execute(
            "SELECT tag_id, cow_id, valid_from, valid_to FROM cfg_v_tag_cow WHERE site_id = %s",
            (site_id,),
        ).fetchall()
        devices = self._conn.execute(
            "SELECT device_id, cow_id, valid_from, valid_to FROM cfg_v_device_cow"
            " WHERE site_id = %s",
            (site_id,),
        ).fetchall()
        zones = self._conn.execute(
            "SELECT reader_id, cam_id, zone_name, roi FROM cfg_v_reader_zone"
            " WHERE site_id = %s AND zone_name IS NOT NULL",
            (site_id,),
        ).fetchall()
        self._conn.commit()
        return Directory(
            tags=[Validity(*r) for r in tags],
            devices=[Validity(*r) for r in devices],
            reader_zones=[ReaderZone(*r) for r in zones],
        )

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        if self._conn.closed or self._conn.broken:
            self._connect()  # raises while the database is still down; the caller retries
        else:
            self._conn.rollback()

    def savepoint(self) -> contextlib.AbstractContextManager:
        return self._conn.transaction()

    def is_transient(self, exc: BaseException) -> bool:
        """Retry the batch later, or isolate bad rows? Lost connections and deployment
        problems (missing grant, table or column) are retried: the rows are fine and must not
        be thrown away. Only data errors (type, range, constraint) mark rows as poison."""
        import psycopg

        return not isinstance(exc, psycopg.DataError | psycopg.IntegrityError)

    def close(self) -> None:
        self._conn.close()
