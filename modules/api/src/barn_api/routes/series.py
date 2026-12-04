"""series: one signal over time, for a cow (with its personal baseline band) or the herd."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Query

from barn_api.auth import Conn, User
from barn_api.routes.cows import CowId, require_cow
from barn_api.series import (
    BASELINE_DAYS,
    BUCKETS,
    METRICS,
    baseline_band,
    check_window,
    value_column,
)
from barn_contracts.http_models import Metric, Series

router = APIRouter(tags=["timeseries"])

DEFAULT_WINDOW = timedelta(days=7)
BucketName = Literal["1m", "1h", "1d"]


def _window(from_: datetime | None, to: datetime | None) -> tuple[datetime, datetime]:
    end = to or datetime.now(UTC)
    return (from_ or end - DEFAULT_WINDOW), end


def _source(rows: list[dict[str, Any]]) -> str | None:
    if not rows:
        return None
    return "sim" if any(r["source"] == "sim" for r in rows) else "real"


def _query(
    conn: psycopg.Connection[Any],
    metric: str,
    bucket: str,
    start: datetime,
    end: datetime,
    site_id: str,
    cow_id: str | None,
) -> list[dict[str, Any]]:
    """Rows with ts, value (aggregated per bucket), coverage and source. Cow or whole herd."""
    spec, b = METRICS[metric], BUCKETS[bucket]
    col = value_column(metric, bucket) + "::float8"
    if cow_id is None:  # herd: median, with the middle half of the cows as the band
        pct = "percentile_cont({}) WITHIN GROUP (ORDER BY " + col + ")"
        value, low, high = pct.format(0.5), pct.format(0.25), pct.format(0.75)
    else:
        value, low, high = f"avg({col})", "NULL::float8", "NULL::float8"
    sql = f"""
        SELECT {b.ts_column} AS ts, {value} AS value, {low} AS low, {high} AS high,
               avg(coverage) AS coverage, max(source) AS source
        FROM {b.table}
        WHERE site_id = %(site)s
          AND (%(cow)s::text IS NULL OR cow_id = %(cow)s)
          AND (%(stored)s::text IS NULL OR metric = %(stored)s)
          AND {b.ts_column} >= %(start)s AND {b.ts_column} < %(end)s
        GROUP BY {b.ts_column} ORDER BY {b.ts_column}
    """  # identifiers come from the fixed tables above; every value is bound
    return conn.execute(
        sql,
        {"site": site_id, "cow": cow_id, "stored": spec.stored, "start": start, "end": end},
    ).fetchall()


def _number(value: Any) -> float | None:
    return None if value is None else float(value)


@router.get("/cows/{cow_id}/series", operation_id="getCowSeries", response_model=Series)
def cow_series(
    cow_id: CowId,
    metric: Metric,
    user: User,
    conn: Conn,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    bucket: BucketName = "1h",
) -> dict[str, Any]:
    """The metric with this cow's own baseline band. Buckets without data are absent."""
    require_cow(conn, user.site_id, cow_id)
    start, end = _window(from_, to)
    check_window(bucket, start, end)
    spec = METRICS[metric.value]
    # Read the weeks before the window too: the band at each point comes from earlier values.
    rows = _query(
        conn, metric.value, bucket, start - timedelta(days=BASELINE_DAYS), end, user.site_id, cow_id
    )
    history = {r["ts"]: float(r["value"]) * spec.scale for r in rows}
    points = []
    for r in rows:
        if r["ts"] < start:
            continue
        band = baseline_band(history, r["ts"], bucket)
        points.append(
            {
                "ts": r["ts"],
                "value": history[r["ts"]],
                "baseline_low": band[0] if band else None,
                "baseline_high": band[1] if band else None,
                "coverage": _number(r["coverage"]),
            }
        )
    return {
        "metric": metric.value,
        "bucket": bucket,
        "unit": spec.unit,
        "points": points,
        "source": _source(rows),
    }


@router.get("/herd/series", operation_id="getHerdSeries", response_model=Series)
def herd_series(
    metric: Metric,
    user: User,
    conn: Conn,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    bucket: BucketName = "1h",
) -> dict[str, Any]:
    """Herd median per bucket; the band is the middle half of the herd (25th to 75th)."""
    start, end = _window(from_, to)
    check_window(bucket, start, end)
    spec = METRICS[metric.value]
    rows = _query(conn, metric.value, bucket, start, end, user.site_id, None)
    points = [
        {
            "ts": r["ts"],
            "value": float(r["value"]) * spec.scale,
            "baseline_low": None if r["low"] is None else float(r["low"]) * spec.scale,
            "baseline_high": None if r["high"] is None else float(r["high"]) * spec.scale,
            "coverage": _number(r["coverage"]),
        }
        for r in rows
    ]
    return {
        "metric": metric.value,
        "bucket": bucket,
        "unit": spec.unit,
        "points": points,
        "source": _source(rows),
    }
