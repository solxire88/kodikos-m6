# infra — spec

Traces to `docs/brief/00-brief.md`: §2 (component choices, deployment, backup), §4.4 (failure behaviour), §4.5 (security now/later), §7.1 M0.

## Purpose

Dev and edge stack: Docker Compose, Mosquitto with auth, Postgres + TimescaleDB, Caddy, go2rtc, backups, UPS (NUT) notes, systemd units and health checks.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | System status page and data-gap banners (camera, reader, wearable, model, disk) |

## Acceptance criteria

- [ ] `make up` starts Mosquitto and Postgres + TimescaleDB with health checks passing, from a clean clone with only `.env` filled in.
- [ ] Mosquitto rejects anonymous clients; credentials come only from env.
- [ ] `docker compose config` validates for every profile.
- [ ] Backup script produces a restorable `pg_dump`; restore script documented and tested once.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Compose: Mosquitto, Postgres 16 + TimescaleDB, health checks, named volumes, restart policies
- [ ] (Must) Mosquitto config: no anonymous, password file generated from env at container start, persistence
- [ ] (Must) Module profiles in Compose so each module can be started alone (`--profile api`, ...)
- [ ] (Must) `db-migrate` service running dbmate against `modules/db/migrations`
- [ ] (Must) go2rtc profile with a looped video file as a fake RTSP camera (M3)
- [ ] (Should) Caddy reverse proxy with local TLS for web + api (`tls internal`)
- [ ] (Should) Nightly `pg_dump` + weekly full backup to a USB mount; restore script; clip watermark cleanup
- [ ] (Should) Host health publisher (`edge-host`: disk %, chrony offset, UPS state) on `barn/{site}/health/edge-host/v1`
- [ ] (Should) systemd unit that starts the stack on boot; NUT notes for graceful shutdown on UPS signal
- [ ] (Should) Role passwords: set `LOGIN PASSWORD` for `barn_*` roles from env after migrations
- [ ] (Cut) Per-device MQTT ACLs and TLS (pilot P5)

## Standalone dev mode

Nothing else is needed. `make up` (root) or `docker compose up -d mosquitto postgres`. Test with `make test MODULE=infra` (validates Compose, configs, and that no secrets are committed).

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=infra` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=infra` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
