-- Time-series hypertables, continuous aggregates and retention (brief 4.1, 4.3).
-- Every row carries source (real|sim), event time ts and ingest_ts.
-- Unique keys make MQTT redelivery idempotent (ON CONFLICT DO NOTHING in ingest).
-- Missing data is no row (or low coverage), never a zero.

-- migrate:up
CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE reader_event (
    site_id     text NOT NULL,
    ts          timestamptz NOT NULL,
    ingest_ts   timestamptz NOT NULL DEFAULT now(),
    source      text NOT NULL CHECK (source IN ('real', 'sim')),
    reader_id   text NOT NULL,
    antenna     smallint NOT NULL,
    tag_id      text NOT NULL,
    tag_type    text NOT NULL,
    rssi        real NOT NULL,
    read_count  integer NOT NULL DEFAULT 1,
    seq         bigint,
    cow_id      text,                  -- resolved through cow_tag at ingest; null if unknown tag
    UNIQUE (site_id, reader_id, tag_id, antenna, ts)
);
SELECT create_hypertable('reader_event', by_range('ts', INTERVAL '1 day'));
CREATE INDEX reader_event_cow_idx ON reader_event (site_id, cow_id, ts DESC);

CREATE TABLE track_obs (
    site_id        text NOT NULL,
    ts             timestamptz NOT NULL,
    ingest_ts      timestamptz NOT NULL DEFAULT now(),
    source         text NOT NULL CHECK (source IN ('real', 'sim')),
    cam_id         text NOT NULL,
    frame_seq      bigint NOT NULL,
    track_id       integer NOT NULL,
    model_name     text NOT NULL,
    model_version  text NOT NULL,
    shadow         boolean NOT NULL DEFAULT false,
    bbox           real[] NOT NULL CHECK (array_length(bbox, 1) = 4),
    det_p          real,
    zone           text,
    posture        text CHECK (posture IN ('standing', 'lying', 'unknown')),
    posture_p      real,
    behaviour      text CHECK (behaviour IN ('eating', 'drinking', 'walking', 'mounting', 'none')),
    behaviour_p    real,
    cow_id         text,
    id_method      text NOT NULL DEFAULT 'unresolved' CHECK (id_method IN ('rfid_bound', 'reid', 'manual', 'unresolved')),
    id_confidence  real NOT NULL DEFAULT 0,
    UNIQUE (site_id, cam_id, model_name, model_version, frame_seq, track_id, ts)
);
SELECT create_hypertable('track_obs', by_range('ts', INTERVAL '6 hours'));
CREATE INDEX track_obs_cow_idx ON track_obs (site_id, cow_id, ts DESC) WHERE cow_id IS NOT NULL;

CREATE TABLE sensor_reading (
    site_id    text NOT NULL,
    ts         timestamptz NOT NULL,
    ingest_ts  timestamptz NOT NULL DEFAULT now(),
    source     text NOT NULL CHECK (source IN ('real', 'sim')),
    device_id  text NOT NULL,
    cow_id     text,                   -- resolved through device_assignment at ingest
    metric     text NOT NULL,
    value      double precision NOT NULL,
    unit       text NOT NULL,
    window_s   integer,
    quality    text NOT NULL DEFAULT 'ok' CHECK (quality IN ('ok', 'suspect', 'invalid')),
    plausible  boolean NOT NULL DEFAULT true,  -- ingest plausibility check (e.g. body temp 35..42 degC)
    UNIQUE (site_id, device_id, metric, ts)
);
SELECT create_hypertable('sensor_reading', by_range('ts', INTERVAL '1 day'));
CREATE INDEX sensor_reading_cow_idx ON sensor_reading (site_id, cow_id, metric, ts DESC);

CREATE TABLE device_status (
    site_id       text NOT NULL,
    ts            timestamptz NOT NULL,
    ingest_ts     timestamptz NOT NULL DEFAULT now(),
    source        text NOT NULL CHECK (source IN ('real', 'sim')),
    device_id     text NOT NULL,
    device_kind   text NOT NULL,
    status        text NOT NULL CHECK (status IN ('online', 'degraded', 'offline')),
    last_will     boolean NOT NULL DEFAULT false,
    battery_pct   real,
    clock_skew_ms integer,
    details       jsonb NOT NULL DEFAULT '{}',
    UNIQUE (site_id, device_id, ts)
);
SELECT create_hypertable('device_status', by_range('ts', INTERVAL '7 days'));

CREATE TABLE system_health (
    site_id    text NOT NULL,
    ts         timestamptz NOT NULL,
    ingest_ts  timestamptz NOT NULL DEFAULT now(),
    source     text NOT NULL DEFAULT 'real' CHECK (source IN ('real', 'sim')),
    component  text NOT NULL,
    status     text NOT NULL CHECK (status IN ('ok', 'degraded', 'down')),
    version    text,
    checks     jsonb NOT NULL DEFAULT '[]',
    UNIQUE (site_id, component, ts)
);
SELECT create_hypertable('system_health', by_range('ts', INTERVAL '7 days'));

CREATE TABLE data_gap (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id        text NOT NULL REFERENCES site,
    scope          text NOT NULL,        -- component or device id: 'cam1', 'reader-feed-1', 'edge-host'
    from_ts        timestamptz NOT NULL,
    to_ts          timestamptz,          -- null while the gap is open
    reason_key     text NOT NULL,
    reason_params  jsonb NOT NULL DEFAULT '{}',
    created_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (to_ts IS NULL OR to_ts >= from_ts)
);
CREATE INDEX data_gap_range_idx ON data_gap (site_id, scope, from_ts, to_ts);

CREATE TABLE cow_feature_1min (
    site_id      text NOT NULL,
    ts           timestamptz NOT NULL,   -- start of the minute
    cow_id       text NOT NULL,
    metric       text NOT NULL,          -- feeding_s, feed_visits, lying_s, activity_index, ...
    value        double precision NOT NULL,
    coverage     real NOT NULL CHECK (coverage >= 0 AND coverage <= 1),
    source       text NOT NULL CHECK (source IN ('real', 'sim')),
    computed_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (site_id, cow_id, metric, ts)
);
SELECT create_hypertable('cow_feature_1min', by_range('ts', INTERVAL '7 days'));

CREATE TABLE sim_truth (
    site_id      text NOT NULL,
    ts           timestamptz NOT NULL,
    ingest_ts    timestamptz NOT NULL DEFAULT now(),
    scenario_id  text NOT NULL,
    kind         text NOT NULL,
    cow_id       text,
    payload      jsonb NOT NULL
);
SELECT create_hypertable('sim_truth', by_range('ts', INTERVAL '7 days'));
CREATE INDEX sim_truth_cow_idx ON sim_truth (site_id, cow_id, ts);

-- Rollups (continuous aggregates). Coverage is averaged so consumers can gate on it.
CREATE MATERIALIZED VIEW cow_feature_1h
WITH (timescaledb.continuous) AS
SELECT site_id, cow_id, metric, source,
       time_bucket(INTERVAL '1 hour', ts) AS bucket,
       avg(value)     AS avg_value,
       sum(value)     AS sum_value,
       min(value)     AS min_value,
       max(value)     AS max_value,
       avg(coverage)  AS coverage,
       count(*)       AS n_minutes
FROM cow_feature_1min
GROUP BY site_id, cow_id, metric, source, bucket
WITH NO DATA;

CREATE MATERIALIZED VIEW cow_feature_1d
WITH (timescaledb.continuous) AS
SELECT site_id, cow_id, metric, source,
       time_bucket(INTERVAL '1 day', ts, 'Africa/Algiers') AS bucket,
       avg(value)     AS avg_value,
       sum(value)     AS sum_value,
       min(value)     AS min_value,
       max(value)     AS max_value,
       avg(coverage)  AS coverage,
       count(*)       AS n_minutes
FROM cow_feature_1min
GROUP BY site_id, cow_id, metric, source, bucket
WITH NO DATA;

SELECT add_continuous_aggregate_policy('cow_feature_1h',
    start_offset => INTERVAL '3 days', end_offset => INTERVAL '1 hour', schedule_interval => INTERVAL '15 minutes');
SELECT add_continuous_aggregate_policy('cow_feature_1d',
    start_offset => INTERVAL '7 days', end_offset => INTERVAL '1 hour', schedule_interval => INTERVAL '1 hour');

-- Compression and retention (brief 4.3)
ALTER TABLE cow_feature_1min SET (timescaledb.compress, timescaledb.compress_segmentby = 'site_id, cow_id, metric');
SELECT add_compression_policy('cow_feature_1min', INTERVAL '7 days');
ALTER TABLE track_obs SET (timescaledb.compress, timescaledb.compress_segmentby = 'site_id, cam_id');
SELECT add_compression_policy('track_obs', INTERVAL '1 day');

SELECT add_retention_policy('reader_event', INTERVAL '90 days');
SELECT add_retention_policy('track_obs', INTERVAL '3 days');
SELECT add_retention_policy('cow_feature_1min', INTERVAL '1 year');
SELECT add_retention_policy('sensor_reading', INTERVAL '1 year');
SELECT add_retention_policy('device_status', INTERVAL '90 days');
SELECT add_retention_policy('system_health', INTERVAL '90 days');

-- migrate:down
DROP MATERIALIZED VIEW IF EXISTS cow_feature_1d;
DROP MATERIALIZED VIEW IF EXISTS cow_feature_1h;
DROP TABLE IF EXISTS sim_truth;
DROP TABLE IF EXISTS cow_feature_1min;
DROP TABLE IF EXISTS data_gap;
DROP TABLE IF EXISTS system_health;
DROP TABLE IF EXISTS device_status;
DROP TABLE IF EXISTS sensor_reading;
DROP TABLE IF EXISTS track_obs;
DROP TABLE IF EXISTS reader_event;
