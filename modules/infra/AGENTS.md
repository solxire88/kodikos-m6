# infra — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §2 (component choices, deployment, backup), §4.4 (failure behaviour), §4.5 (security now/later), §7.1 M0.

## Boundaries

- Work only inside `modules/infra/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make up / make down / make logs
make test MODULE=infra
docker compose config
```

## Gotchas

- Never commit a Mosquitto password file or a `.env`. The entrypoint writes `/mosquitto/config/passwd` from `MQTT_USERNAME`/`MQTT_PASSWORD`.
- TimescaleDB image is `timescale/timescaledb:latest-pg16`; community features are under the Timescale License (fine for self-hosting).
- Keep the barn offline-capable: no image pulls at runtime, no external CDNs.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
