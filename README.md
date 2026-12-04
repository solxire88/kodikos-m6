# Barn management system

A local-first barn system that fuses one camera, RFID identity and per-cow records (and later a wearable) into early warnings for illness, injury, heat and calving.
It runs on one edge machine in Docker Compose and works offline. The web app is in English and Arabic (right to left).
The CV model does not exist yet: it sits behind a versioned adapter, and a simulator drives the system on the same MQTT topics as real devices.
Swapping the simulator for real devices, or the mock for a trained model, is a configuration change, not a rewrite.
Source of truth: [`docs/brief/00-brief.md`](docs/brief/00-brief.md).

## Three constraints that never bend

1. **No cloud dependency for core functions.** Ingest, identity, detection, alerts and the UI work with no internet.
2. **Agents propose, services execute, people approve.** No LLM in the alert path; notes and documents are untrusted text.
3. **English and Arabic, right to left, from the first screen.** Every string is an i18n key; APIs return message keys.

## Modules

| Module | Wave | Purpose |
| --- | --- | --- |
| [`infra`](modules/infra) | 0 | Compose, Mosquitto with auth, Postgres + TimescaleDB, go2rtc, Caddy, backups, systemd |
| [`db`](modules/db) | 0 | dbmate migrations, hypertables, roles, agent and config views, seed |
| [`simulator`](modules/simulator) | 1 | `barnsim`: herd, rhythms, latent states, faults, backfill, demo mode, ground truth |
| [`ingest`](modules/ingest) | 1 | MQTT → DB, idempotent writes, identity binding rule, heartbeats, data gaps |
| [`detection`](modules/detection) | 1 | Features, baselines, herd correction, rules, alert lifecycle |
| [`api`](modules/api) | 1 | FastAPI: REST + SSE, documents, agent tool endpoints |
| [`web`](modules/web) | 1 | React PWA, English + Arabic RTL |
| [`vision`](modules/vision) | 1 | Frame grab, tracking, `CowModel` adapters, observations, clips |
| [`orchestrator`](modules/orchestrator) | 1 | Model registry, scheduling, shadow comparison, watchdog, tool API |
| [`docs-worker`](modules/docs-worker) | 1 | PDF text and OCR (Arabic + English), chunks, full-text search |
| [`agents`](modules/agents) | 2 | Supervisor, Herd Insights, Model Ops, Records; fake LLM in tests |
| [`edge-devices`](modules/edge-devices) | 2 | RFID reader adapters, heartbeat, wearable stub (pilot) |

Shared: [`contracts/`](contracts) (the only place modules meet) · [`packages/contracts-py`](packages/contracts-py), [`packages/contracts-ts`](packages/contracts-ts) (generated) · [`packages/testkit`](packages/testkit). Map and waves: [`docs/modules/README.md`](docs/modules/README.md). Status: [`docs/plan/BOARD.md`](docs/plan/BOARD.md).

## Quick start

Needs: Docker, [uv](https://docs.astral.sh/uv/), Node 22 + pnpm.

```bash
cp .env.example .env          # set passwords
make up                       # Mosquitto + Postgres/TimescaleDB + migrations
make test MODULE=simulator    # test one module (works without `make up`)
make test-all                 # contracts + every module
make help                     # everything else
```

## How the team works

Each person (and their AI agent) owns one module, works in its own git worktree on `mod/<module>/<topic>`, and touches nothing outside it. Contracts change only through a dedicated PR. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md), then [`AGENTS.md`](AGENTS.md) and the playbooks in [`docs/agents/`](docs/agents/).
