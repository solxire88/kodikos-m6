# db

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-green)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Schema and seed: every table in brief §4, hypertables, continuous aggregates, retention, roles, read-only agent and config views, seed data.

| | |
| --- | --- |
| Brief | §4.1 (data model), §4.2 (notes and documents), §4.3 (time series), §3.5 safety rules (scoped roles) |
| Wave | 0 |
| Owns | `modules/db/migrations/*.sql` (dbmate), `modules/db/seed/`, the DB structure behind `contracts/db/` |
| Consumes | nothing |
| Produces | tables, views, roles and NOTIFY channels listed in `contracts/db/` |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
docker compose up -d postgres     # repo root
make -C modules/db migrate        # dbmate (in Docker) applies migrations/
make -C modules/db seed           # site, cam1, readers, zones, mock model, 40 cows; admin if SEED_ADMIN_PASSWORD is set
make test MODULE=db
```

## Seed data other modules rely on

| What | Value |
| --- | --- |
| Site | `site-dev` |
| Camera / readers | `cam1`; `reader-feed-1` (zone `feed_alley`), `reader-gate-1` (zone `gate`) |
| Herd | `barn_testkit.herd.sample_herd(40, seed=42)`: cows `4100`–`4139`, one UHF tag each (`cow.uhf_tag`). **The simulator must use the same call** so its tag reads resolve. |
| Wearables | one per cow, `device_id = wear-<cow_id>`, assigned from 2026-01-01 |
| Model | `cow-behav@0.0.0-mock`, state `live`, bound to all its capabilities, scheduled on `cam1` at 2 fps |
| Admin user | username `SEED_ADMIN_USERNAME` (default `admin`), password from `SEED_ADMIN_PASSWORD`, stored in the API's format `scrypt$16384$8$1$<salt>$<key>` (base64url, no padding), hashed by `tools/seed.py`. Log in through the API with it. |

`seed/002_models.sql` and `seed/003_herd.sql` are generated: `make -C modules/db gen-seed`. `make lint` fails if they are stale.

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
