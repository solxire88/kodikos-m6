# db — spec

Traces to `docs/brief/00-brief.md`: §4.1 (data model), §4.2 (notes and documents), §4.3 (time series), §3.5 safety rules (scoped roles).

## Purpose

Schema and seed: every table in brief §4, hypertables, continuous aggregates, retention, roles, read-only agent and config views, seed data.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | RFID events resolved to cows through a tag table, with an explicit "unresolved" state |
| Must | Records import from CSV (cows, tags, insemination, calving, treatments) |
| Must | Per-cow notes and document upload (PDF, photo) on one timeline with alerts |

## Acceptance criteria

- [x] All migrations apply on a fresh TimescaleDB, roll back with their `down` sections, and re-apply.
- [x] Every table has `site_id`; every time-series table has `source`, `ts`, `ingest_ts` and an idempotency key.
- [x] `barn_agent_ro` can read only `agent_v_*` views; `barn_detection` cannot read `sim_truth`.
- [x] Seed loads a 40-cow sim herd, one camera, two readers, zones and a mock model.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) Core tables (brief 4.1/4.2) with FKs, checks and append-only record events — done in `20261204000001`
- [x] (Must) Hypertables with idempotent unique keys — done in `20261204000002`
- [x] (Must) Roles, `agent_v_*` and `cfg_v_*` views, NOTIFY triggers — done in `20261204000003`
- [x] (Must) Integration test: up → down → up on TimescaleDB (runs when `TEST_DATABASE_URL` is set; in CI)
- [x] (Must) Seed SQL: site, camera `cam1`, readers `reader-feed-1`/`reader-gate-1`, zones, mock model, 40-cow herd, admin user (API scrypt format, from `SEED_ADMIN_PASSWORD`) — `seed/`, `tools/seed.py`
- [ ] (Should) Continuous aggregates tuned (bucket timezone, refresh windows) once features exist
- [x] (Should) Retention and compression verified with a 30-day backfill — `tests/test_timeseries.py` (incl. late writes into compressed chunks)
- [x] (Should) Role permission tests (each `barn_*` role can do only what `contracts/db/README.md` says) — `tests/test_roles.py`; gaps fixed in `20261204120000`
- [x] (Should) NOTIFY channel tests — `tests/test_notify.py`
- [ ] (Should) pgvector extension migration (pilot), after Arabic embedding quality is tested
- [ ] (Cut) Multi-site tenancy beyond the `site_id` column

## Standalone dev mode

Run a throwaway TimescaleDB: `docker compose up -d postgres`, then `make -C modules/db migrate` (dbmate in Docker, host network) and `make -C modules/db seed`. Tests: static checks always run; set `TEST_DATABASE_URL=postgres://barn:<pw>@localhost:5432/postgres` to run the DB tests (up/down/up, seed, roles, NOTIFY, time series). Each run creates and drops `test_<random>` databases.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=db` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=db` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Continuous aggregates use the policies from the scaffold; tune refresh windows once detection writes real features.
- pgvector (pilot) not started.
- Roles get `LOGIN` only through `modules/infra/postgres/set-role-passwords.sh`; in dev, modules connect as the admin user.
- New tables for other modules (`det_`, `orch_`, `ing_`) must add their own grants in the same migration (`ALTER DEFAULT PRIVILEGES` is not used).
