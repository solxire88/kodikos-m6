# db

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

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
make -C modules/db seed           # loads seed/ (when written)
make test MODULE=db
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
