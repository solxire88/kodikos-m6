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
