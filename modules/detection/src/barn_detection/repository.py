"""Storage behind one interface: Postgres for real, memory for tests.

The feature builder is set-based SQL (one INSERT ... SELECT per metric group and day) so a
30-day history is built in seconds. `cow_feature_1min` rows are upserted, so rebuilding a
range is safe and picks up late data.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol

from barn_detection.records import ReproEvent
from barn_detection.signals import WindowRow

WEARABLE_METRICS = ("activity_index", "lying_min", "rumination_min", "body_temp_c")
RATE_METRICS = ("lying_min", "rumination_min", "steps")  # a window total spread over its minutes
VISIT_GAP_MIN = 3  # a feed visit ends after this many minutes without a read


@dataclass(frozen=True)
class CowInfo:
    cow_id: str
    status: str


@dataclass(frozen=True)
class Gap:
    scope: str
    from_ts: datetime
    to_ts: datetime | None
    reason_key: str = "gap.reason.unknown"
    reason_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Suppression:
    cow_id: str
    alert_type: str
    starts_at: datetime
    ends_at: datetime


@dataclass
class AlertRow:
    id: int
    cow_id: str | None
    type: str
    severity: str
    score: float
    status: str
    dedup_key: str
    opened_at: datetime
    closed_at: datetime | None = None
    updated_at: datetime | None = None


class Repository(Protocol):
    def site_source(self) -> str: ...
    def cows(self) -> list[CowInfo]: ...
    def feed_readers(self) -> list[str]: ...
    def feature_range(self, t0: datetime, t1: datetime) -> tuple[datetime, datetime] | None: ...
    def build_features(self, t0: datetime, t1: datetime, source: str) -> int: ...
    def window_rows(self, t0: datetime, t1: datetime) -> list[WindowRow]: ...
    def gaps(self, t0: datetime, t1: datetime) -> list[Gap]: ...
    def device_kinds(self, since: datetime) -> dict[str, str]: ...
    def repro_events(self) -> dict[str, list[ReproEvent]]: ...
    def suppressions(self, at: datetime) -> list[Suppression]: ...
    def alerts_active(self) -> list[AlertRow]: ...
    def alerts_since(self, since: datetime) -> list[AlertRow]: ...
    def mounting_frames(self, t0: datetime, t1: datetime, min_conf: float) -> dict[str, int]: ...
    def insert_alert(self, row: dict[str, Any]) -> int: ...
    def update_alert(self, alert_id: int, fields: dict[str, Any]) -> None: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


# ------------------------------------------------------------------ window normalisation
def window_row(
    cow: str, signal: str, start: datetime, spec: dict[str, Any], window_min: int,
    total: float, cov_sum: float, n: int, mean_value: float,
) -> WindowRow | None:  # fmt: skip
    """Turn raw per-minute sums into one comparable window value (missing is not zero)."""
    cadence = spec.get("cadence_min")
    if spec["kind"] == "sum":
        if cov_sum <= 0:
            return None
        return WindowRow(
            cow, signal, start, total / cov_sum * window_min, min(1.0, cov_sum / window_min)
        )
    if cadence:
        return WindowRow(cow, signal, start, mean_value, min(1.0, n / (window_min / cadence)))
    if cov_sum <= 0:
        return None
    return WindowRow(cow, signal, start, total / cov_sum, min(1.0, cov_sum / window_min))


# ------------------------------------------------------------------ memory
class MemoryRepository:
    """In-memory stand-in. Tests hand it window rows directly; features are a no-op."""

    def __init__(self) -> None:
        self.windows: list[WindowRow] = []
        self.cow_list: list[CowInfo] = []
        self.readers: list[str] = ["reader-feed-1"]
        self.gap_list: list[Gap] = []
        self.kinds: dict[str, str] = {}
        self.repro: dict[str, list[ReproEvent]] = {}
        self.mute: list[Suppression] = []
        self.alerts: dict[int, dict[str, Any]] = {}
        self.mounting: dict[str, int] = {}
        self.source = "sim"
        self.built: list[tuple[datetime, datetime]] = []
        self.commits = 0
        self._next = 1

    def site_source(self) -> str:
        return self.source

    def cows(self) -> list[CowInfo]:
        return self.cow_list

    def feed_readers(self) -> list[str]:
        return self.readers

    def feature_range(self, t0, t1):
        return (
            None
            if not self.built
            else (min(b[0] for b in self.built), max(b[1] for b in self.built))
        )

    def build_features(self, t0, t1, source):
        self.built.append((t0, t1))
        return 0

    def window_rows(self, t0, t1):
        return [w for w in self.windows if t0 <= w.start < t1]

    def gaps(self, t0, t1):
        return [g for g in self.gap_list if g.from_ts < t1 and (g.to_ts is None or g.to_ts > t0)]

    def device_kinds(self, since):
        return self.kinds

    def repro_events(self):
        return self.repro

    def suppressions(self, at):
        return [s for s in self.mute if s.starts_at <= at < s.ends_at]

    def _row(self, i: int, a: dict[str, Any]) -> AlertRow:
        return AlertRow(
            i,
            a["cow_id"],
            a["type"],
            a["severity"],
            a["score"],
            a["status"],
            a["dedup_key"],
            a["opened_at"],
            a.get("closed_at"),
            a.get("updated_at"),
        )

    def alerts_active(self):
        return [
            self._row(i, a)
            for i, a in self.alerts.items()
            if a["status"] in ("open", "acknowledged")
        ]

    def alerts_since(self, since):
        out = []
        for i, a in self.alerts.items():
            if a["opened_at"] >= since or a.get("closed_at") is None or a["closed_at"] >= since:
                out.append(self._row(i, a))
        return out

    def mounting_frames(self, t0, t1, min_conf):
        return self.mounting

    def insert_alert(self, row):
        i, self._next = self._next, self._next + 1
        self.alerts[i] = {
            **row,
            "status": "open",
            "closed_at": None,
            "updated_at": row["opened_at"],
        }
        return i

    def update_alert(self, alert_id, fields):
        self.alerts[alert_id].update(fields)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


# ------------------------------------------------------------------ postgres
class PgRepository:
    def __init__(self, url: str, site_id: str, rules: dict[str, Any], role: str | None = None):
        import psycopg

        self.site = site_id
        self.rules = rules
        self.window_min = int(rules["window_h"]) * 60
        self._conn = psycopg.connect(url)
        if role:
            self._conn.execute(f"SET ROLE {role}")

    def close(self) -> None:
        self._conn.close()

    def _q(self, sql: str, params: dict[str, Any] | tuple = ()) -> list[tuple]:
        return self._conn.execute(sql, params).fetchall()

    def site_source(self) -> str:
        for table in ("reader_event", "sensor_reading"):
            rows = self._q(
                f"SELECT source FROM {table} WHERE site_id = %s ORDER BY ts DESC LIMIT 1",
                (self.site,),
            )
            if rows:
                return rows[0][0]
        return "real"

    def cows(self) -> list[CowInfo]:
        rows = self._q(
            "SELECT cow_id, status FROM cow WHERE site_id = %s AND sex = 'female'"
            " AND status IN ('lactating', 'dry', 'heifer')",
            (self.site,),
        )
        return [CowInfo(*r) for r in rows]

    def feed_readers(self) -> list[str]:
        rows = self._q(
            "SELECT DISTINCT reader_id FROM cfg_v_reader_zone WHERE site_id = %s"
            " AND reader_kind = 'feed_fence'",
            (self.site,),
        )
        return [r[0] for r in rows]

    def feature_range(self, t0, t1):
        row = self._q(
            "SELECT min(ts), max(ts) FROM cow_feature_1min WHERE site_id = %s"
            " AND ts >= %s AND ts < %s",
            (self.site, t0, t1),
        )[0]
        return None if row[0] is None else (row[0], row[1])

    # ---- features
    def build_features(self, t0: datetime, t1: datetime, source: str) -> int:
        p = {"site": self.site, "t0": t0, "t1": t1, "src": source,
             "gap": f"{VISIT_GAP_MIN} minutes", "rate": list(RATE_METRICS),
             "metrics": [m for m in self.rules["signals"] if m in WEARABLE_METRICS]}  # fmt: skip
        n = 0
        for sql in (_FEEDING_SQL, _WEARABLE_SQL):
            cur = self._conn.execute(sql, p)
            n += max(cur.rowcount, 0)
        return n

    def window_rows(self, t0: datetime, t1: datetime) -> list[WindowRow]:
        specs = self.rules["signals"]
        origin = self._q(
            "SELECT ('2000-01-01 00:00:00'::timestamp AT TIME ZONE %s)",
            (self.rules.get("timezone", "UTC"),),
        )[0][0]
        rows = self._q(
            "SELECT cow_id, metric, date_bin(%s::interval, ts, %s::timestamptz) AS w,"
            " sum(value), sum(coverage), count(*), avg(value)"
            " FROM cow_feature_1min WHERE site_id = %s AND ts >= %s AND ts < %s"
            " AND metric = ANY(%s) GROUP BY 1, 2, 3",
            (f"{self.window_min} minutes", origin, self.site, t0, t1, list(specs)),
        )
        out = []
        for cow, metric, start, total, cov_sum, n, mean in rows:
            r = window_row(cow, metric, start, specs[metric], self.window_min,
                           float(total), float(cov_sum), int(n), float(mean))  # fmt: skip
            if r is not None:
                out.append(r)
        return out

    # ---- context
    def gaps(self, t0, t1):
        rows = self._q(
            "SELECT scope, from_ts, to_ts, reason_key, reason_params FROM data_gap"
            " WHERE site_id = %s AND from_ts < %s AND coalesce(to_ts, 'infinity') > %s",
            (self.site, t1, t0),
        )
        return [Gap(*r) for r in rows]

    def device_kinds(self, since):
        rows = self._q(
            "SELECT DISTINCT ON (device_id) device_id, device_kind FROM device_status"
            " WHERE site_id = %s AND ts >= %s ORDER BY device_id, ts DESC",
            (self.site, since),
        )
        kinds = {r[0]: r[1] for r in rows}
        for (component,) in self._q(
            "SELECT DISTINCT component FROM system_health WHERE site_id = %s AND ts >= %s",
            (self.site, since),
        ):
            kinds.setdefault(component, "component")
        return kinds

    def repro_events(self):
        rows = self._q(
            "SELECT id, cow_id, kind, event_date, details, corrects_event_id"
            " FROM repro_event WHERE site_id = %s",
            (self.site,),
        )
        out: dict[str, list[ReproEvent]] = defaultdict(list)
        for i, cow, kind, d, details, corrects in rows:
            out[cow].append(ReproEvent(i, kind, d, details or {}, corrects))
        return dict(out)

    def suppressions(self, at):
        rows = self._q(
            "SELECT cow_id, alert_type, starts_at, ends_at FROM alert_suppression"
            " WHERE site_id = %s AND starts_at <= %s AND ends_at > %s",
            (self.site, at, at),
        )
        return [Suppression(*r) for r in rows]

    # ---- alerts
    def alerts_active(self):
        rows = self._q(
            "SELECT id, cow_id, type, severity, score, status, dedup_key, opened_at,"
            " closed_at, updated_at FROM alert WHERE site_id = %s"
            " AND status IN ('open', 'acknowledged')",
            (self.site,),
        )
        return [AlertRow(*r) for r in rows]

    def alerts_since(self, since):
        rows = self._q(
            "SELECT id, cow_id, type, severity, score, status, dedup_key, opened_at,"
            " closed_at, updated_at FROM alert WHERE site_id = %s AND (opened_at >= %s"
            " OR closed_at IS NULL OR closed_at >= %s)",
            (self.site, since, since),
        )
        return [AlertRow(*r) for r in rows]

    def mounting_frames(self, t0, t1, min_conf):
        rows = self._q(
            "SELECT cow_id, count(*) FROM track_obs WHERE site_id = %s AND NOT shadow"
            " AND behaviour = 'mounting' AND id_method = 'rfid_bound' AND cow_id IS NOT NULL"
            " AND id_confidence >= %s AND ts >= %s AND ts < %s GROUP BY cow_id",
            (self.site, min_conf, t0, t1),
        )
        return {cow: int(n) for cow, n in rows}

    def insert_alert(self, row: dict[str, Any]) -> int:
        from psycopg.types.json import Jsonb

        r = self._q(
            "INSERT INTO alert (site_id, cow_id, type, severity, score, title_key, title_params,"
            " evidence, rule_version, dedup_key, source, opened_at, updated_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                self.site,
                row["cow_id"],
                row["type"],
                row["severity"],
                row["score"],
                row["title_key"],
                Jsonb(row["title_params"]),
                Jsonb(row["evidence"]),
                row["rule_version"],
                row["dedup_key"],
                row["source"],
                row["opened_at"],
                row["opened_at"],
            ),
        )
        return int(r[0][0])

    def update_alert(self, alert_id: int, fields: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb

        allowed = {
            "severity",
            "score",
            "evidence",
            "title_params",
            "status",
            "closed_at",
            "updated_at",
        }
        assert set(fields) <= allowed, set(fields) - allowed
        sets = ", ".join(f"{k} = %s" for k in fields)
        vals = [Jsonb(v) if k in ("evidence", "title_params") else v for k, v in fields.items()]
        self._conn.execute(f"UPDATE alert SET {sets} WHERE id = %s AND site_id = %s",
                           (*vals, alert_id, self.site))  # fmt: skip

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()


# ------------------------------------------------------------------ feature SQL
_FEEDING_SQL = """
WITH feed_readers AS (
    SELECT DISTINCT reader_id FROM cfg_v_reader_zone
    WHERE site_id = %(site)s AND reader_kind = 'feed_fence'
),
minutes AS (
    SELECT g AS ts FROM generate_series(%(t0)s::timestamptz,
        %(t1)s::timestamptz - interval '1 minute', interval '1 minute') g
),
covered AS (   -- minutes in which every feed-fence reader was alive (no open data_gap on it)
    SELECT m.ts FROM minutes m
    WHERE NOT EXISTS (
        SELECT 1 FROM data_gap g
        WHERE g.site_id = %(site)s AND g.scope IN (SELECT reader_id FROM feed_readers)
          AND g.from_ts < m.ts + interval '1 minute' AND coalesce(g.to_ts, 'infinity') > m.ts)
),
tagged AS (    -- minutes in which the cow carried an RFID tag (no tag, no feeding data)
    SELECT t.cow_id, c.ts
    FROM covered c
    JOIN cow_tag t ON t.site_id = %(site)s AND t.tag_type <> 'visual'
         AND t.valid_from <= c.ts AND coalesce(t.valid_to, 'infinity') > c.ts
    JOIN cow ON cow.site_id = t.site_id AND cow.cow_id = t.cow_id
         AND cow.status IN ('lactating', 'dry', 'heifer')
    GROUP BY t.cow_id, c.ts
),
reads AS (
    SELECT DISTINCT cow_id, date_trunc('minute', ts) AS m FROM reader_event
    WHERE site_id = %(site)s AND cow_id IS NOT NULL
      AND reader_id IN (SELECT reader_id FROM feed_readers)
      AND ts >= %(t0)s::timestamptz - %(gap)s::interval AND ts < %(t1)s::timestamptz
),
starts AS (
    SELECT cow_id, m FROM (
        SELECT cow_id, m, lag(m) OVER (PARTITION BY cow_id ORDER BY m) AS prev FROM reads) x
    WHERE m >= %(t0)s::timestamptz AND (prev IS NULL OR m - prev > %(gap)s::interval)
)
INSERT INTO cow_feature_1min (site_id, cow_id, metric, ts, value, coverage, source)
SELECT %(site)s, g.cow_id, v.metric, g.ts,
       CASE v.metric WHEN 'feeding_min' THEN (r.m IS NOT NULL)::int ELSE (s.m IS NOT NULL)::int END,
       1.0, %(src)s
FROM tagged g
CROSS JOIN (VALUES ('feeding_min'), ('feed_visits')) v(metric)
LEFT JOIN reads r ON r.cow_id = g.cow_id AND r.m = g.ts
LEFT JOIN starts s ON s.cow_id = g.cow_id AND s.m = g.ts
ON CONFLICT (site_id, cow_id, metric, ts)
DO UPDATE SET value = EXCLUDED.value, coverage = EXCLUDED.coverage,
              source = EXCLUDED.source, computed_at = now()
"""

_WEARABLE_SQL = """
INSERT INTO cow_feature_1min (site_id, cow_id, metric, ts, value, coverage, source)
SELECT s.site_id, s.cow_id, s.metric, m.ts,
       CASE WHEN s.metric = ANY(%(rate)s) AND coalesce(s.window_s, 0) > 0
            THEN s.value / (s.window_s / 60.0) ELSE s.value END,
       1.0, s.source
FROM sensor_reading s
CROSS JOIN LATERAL generate_series(
    date_trunc('minute', s.ts) - (CASE WHEN coalesce(s.window_s, 0) > 0 THEN s.window_s ELSE 0 END)
        * interval '1 second',
    date_trunc('minute', s.ts) - (CASE WHEN coalesce(s.window_s, 0) > 0 THEN 1 ELSE 0 END)
        * interval '1 minute',
    interval '1 minute') AS m(ts)
WHERE s.site_id = %(site)s AND s.cow_id IS NOT NULL AND s.plausible AND s.quality = 'ok'
  AND s.metric = ANY(%(metrics)s)
  AND s.ts >= %(t0)s::timestamptz AND s.ts < %(t1)s::timestamptz + interval '1 hour'
  AND m.ts >= %(t0)s::timestamptz AND m.ts < %(t1)s::timestamptz
ON CONFLICT (site_id, cow_id, metric, ts)
DO UPDATE SET value = EXCLUDED.value, coverage = EXCLUDED.coverage,
              source = EXCLUDED.source, computed_at = now()
"""


def utc(ts: datetime) -> datetime:
    return ts.astimezone(UTC)


def local_date(ts: datetime, tz: Any) -> date:
    return ts.astimezone(tz).date()


def _json(v: Any) -> str:
    return json.dumps(v, separators=(",", ":"))
