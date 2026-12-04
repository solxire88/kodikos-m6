# infra

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Dev and edge stack: Docker Compose, Mosquitto with auth, Postgres + TimescaleDB, Caddy, go2rtc, backups, UPS (NUT) notes, systemd units and health checks.

| | |
| --- | --- |
| Brief | §2 (component choices, deployment, backup), §4.4 (failure behaviour), §4.5 (security now/later), §7.1 M0 |
| Wave | 0 |
| Owns | `docker-compose.yml` (root), `modules/infra/{mosquitto,caddy,go2rtc,systemd,backup,nut}/` |
| Consumes | nothing |
| Produces | running broker, database, relay; backup files; `system.health.v1` for `edge-host` (Should) |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
cp .env.example .env              # repo root; fill in passwords
make up                           # Mosquitto + Postgres/TimescaleDB
make test MODULE=infra            # compose config + config checks
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.

## Running the demo without an override file

Everything a module needs to start comes from `docker-compose.yml` and `.env` (copy `.env.example`): database and broker credentials, `SESSION_SECRET`, the three `AGENT_TOKEN_*` values (the API passes `AGENT_TOKEN_MODEL_OPS` on to the orchestrator), and the S3 keys. The API keeps uploaded documents in the `api-data` volume, which `docs-worker` shares. Replace every `change-me` before exposing the stack beyond localhost.

## Demo data and clips

- **`db-seed`** applies `modules/db/seed/001-003` (site, camera, readers, zones, mock model, 40 cows) before any module starts. The admin user is not part of it: run `make -C modules/db seed` with `SEED_ADMIN_PASSWORD` to log in to the app.
- **Backfill without MQTT.** `docker compose --profile demo up -d` records 30 days with the simulator into a file (`backfill-record`), loads it with `barn-ingest --replay` (`backfill-load`), then runs the simulator live from where the history ended. History over the broker overflows Mosquitto's queue, drops messages and makes ingest see every wearable as silent. The history's closing "simulator stopped" messages are dropped before loading (they would open a gap on every device). Both steps are skipped once the `backfill` volume has a finished load; `docker compose down -v` resets it.
- **Clips bucket.** `s3` (SeaweedFS with an S3 gateway, profile `s3`, started with `vision` and `edge`). Keys and port come from `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_PORT`. Vision creates the bucket `CLIP_S3_BUCKET` on first use. Dev credentials only; a real site needs a key pair limited to that bucket, a retention rule, and a way to read clips back (the API has no route yet).
