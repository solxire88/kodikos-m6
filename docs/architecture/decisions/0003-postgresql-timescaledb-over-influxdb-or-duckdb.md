# ADR 0003: PostgreSQL + TimescaleDB over InfluxDB or DuckDB

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

Alerts must join time series to cow records, calvings, notes and users (brief §2, §4).

## Decision

One PostgreSQL 16 database with the TimescaleDB extension: hypertables, continuous aggregates, compression and retention. Migrations are plain SQL with dbmate.

## Rejected alternative

InfluxDB: a second store and query language, and joins with records become application code. DuckDB: single-writer embedded OLAP; keep it for offline analysis of exported Parquet. Plain Postgres would also work at this volume, but Timescale gives compression, retention and rollups for free.

## Consequences

TimescaleDB community features are under the Timescale License (not Apache 2.0): fine for self-hosting. Unique keys on hypertables must include `ts`.
