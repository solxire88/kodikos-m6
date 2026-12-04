"""30-day backfill: continuous aggregates, compression and retention policies (brief 4.3).

Runs the real TimescaleDB policy jobs with run_job() on a dedicated database.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from tools.seed import apply_seed

from barn_testkit.db import migrated_database, require_test_db

pytestmark = pytest.mark.db

COWS = ("4100", "4101", "4102")
DAYS = 30
VALUE = 30.0  # feeding seconds per minute
COVERAGE = 0.8


@pytest.fixture(scope="module")
def ts_db() -> Iterator[str]:
    """Fresh seeded database with 30 days of per-minute features for three cows."""
    import psycopg

    with migrated_database(require_test_db()) as url:
        apply_seed(url)
        with psycopg.connect(url) as conn:
            conn.execute(
                "INSERT INTO cow_feature_1min (site_id, ts, cow_id, metric, value, coverage,"
                " source) SELECT 'site-dev', t, c, 'feeding_s', %s, %s, 'sim'"
                " FROM generate_series(date_trunc('minute', now()) - make_interval(days => %s),"
                " date_trunc('minute', now()), interval '1 minute') AS t,"
                " unnest(%s::text[]) AS c",
                (VALUE, COVERAGE, DAYS, list(COWS)),
            )
        yield url


def _autocommit(url: str):
    import psycopg

    return psycopg.connect(url, autocommit=True)


def _run_policy(conn, hypertable: str, proc: str) -> None:
    job_id = conn.execute(
        "SELECT job_id FROM timescaledb_information.jobs"
        " WHERE hypertable_name = %s AND proc_name = %s",
        (hypertable, proc),
    ).fetchone()
    assert job_id, f"no {proc} job on {hypertable}"
    conn.execute(f"CALL run_job({job_id[0]})")


def test_daily_rollup_and_agent_view(ts_db):
    with _autocommit(ts_db) as conn:
        conn.execute("CALL refresh_continuous_aggregate('cow_feature_1d', NULL, NULL)")
        rows = conn.execute(
            "SELECT cow_id, count(*), max(n_minutes), min(coverage), max(coverage),"
            " max(sum_value) FROM cow_feature_1d GROUP BY cow_id ORDER BY cow_id"
        ).fetchall()
        assert [r[0] for r in rows] == list(COWS)
        for _cow, days, max_minutes, min_cov, max_cov, max_sum in rows:
            assert DAYS <= days <= DAYS + 2
            assert max_minutes == 1440, "a full local day has 1440 minutes"
            assert min_cov == pytest.approx(COVERAGE) and max_cov == pytest.approx(COVERAGE)
            assert max_sum == pytest.approx(1440 * VALUE)
        view_rows = conn.execute(
            "SELECT count(*) FROM agent_v_cow_feature_daily WHERE cow_id = %s", (COWS[0],)
        ).fetchone()[0]
        assert view_rows == rows[0][1]


def test_hourly_rollup(ts_db):
    with _autocommit(ts_db) as conn:
        conn.execute("CALL refresh_continuous_aggregate('cow_feature_1h', NULL, NULL)")
        full_hours = conn.execute(
            "SELECT count(*) FROM cow_feature_1h WHERE cow_id = %s AND n_minutes = 60",
            (COWS[0],),
        ).fetchone()[0]
        assert full_hours >= DAYS * 24 - 1


def test_compression_keeps_data_and_accepts_late_rows(ts_db):
    with _autocommit(ts_db) as conn:
        count_sql = "SELECT count(*) FROM cow_feature_1min"
        before = conn.execute(count_sql).fetchone()[0]
        _run_policy(conn, "cow_feature_1min", "policy_compression")
        compressed = conn.execute(
            "SELECT count(*) FROM timescaledb_information.chunks"
            " WHERE hypertable_name = 'cow_feature_1min' AND is_compressed"
        ).fetchone()[0]
        assert compressed >= 2, "chunks older than 7 days should be compressed"
        assert conn.execute(count_sql).fetchone()[0] == before

        # Redelivered and recomputed rows for an old (compressed) minute must not fail.
        old_minute = "date_trunc('minute', now()) - interval '20 days'"  # inside a compressed chunk
        conn.execute(
            "INSERT INTO cow_feature_1min (site_id, ts, cow_id, metric, value, coverage, source)"
            f" VALUES ('site-dev', {old_minute}, '4100', 'feeding_s', 1, 1, 'sim')"
            " ON CONFLICT DO NOTHING"
        )
        conn.execute(
            "INSERT INTO cow_feature_1min (site_id, ts, cow_id, metric, value, coverage, source)"
            f" VALUES ('site-dev', {old_minute}, '4100', 'feeding_s', 7, 1, 'sim')"
            " ON CONFLICT (site_id, cow_id, metric, ts) DO UPDATE SET value = EXCLUDED.value"
        )
        assert conn.execute(count_sql).fetchone()[0] == before
        value = conn.execute(
            f"SELECT value FROM cow_feature_1min WHERE cow_id = '4100' AND ts = {old_minute}"
        ).fetchone()[0]
        assert value == 7


def test_retention_drops_only_expired_rows(ts_db):
    with _autocommit(ts_db) as conn:
        for age in ("5 days", "1 hour"):
            conn.execute(
                "INSERT INTO track_obs (site_id, ts, source, cam_id, frame_seq, track_id,"
                " model_name, model_version, bbox) VALUES ('site-dev',"
                f" now() - interval '{age}', 'sim', 'cam1', 1, 1, 'cow-behav', '0.0.0-mock',"
                " '{0,0,1,1}')"
            )
        for age in ("100 days", "1 hour"):
            conn.execute(
                "INSERT INTO reader_event (site_id, ts, source, reader_id, antenna, tag_id,"
                f" tag_type, rssi) VALUES ('site-dev', now() - interval '{age}', 'sim',"
                " 'reader-feed-1', 1, 'E28011606000000000000000', 'uhf_epc', -50)"
            )
        _run_policy(conn, "track_obs", "policy_retention")
        _run_policy(conn, "reader_event", "policy_retention")
        track = conn.execute("SELECT count(*) FROM track_obs").fetchone()[0]
        reads = conn.execute("SELECT count(*) FROM reader_event").fetchone()[0]
        assert track == 1, "track_obs keeps 3 days"
        assert reads == 1, "reader_event keeps 90 days"
