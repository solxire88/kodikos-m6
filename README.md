# MooVision

**AI that helps dairy companies look after their cows.** MooVision watches the barn, tells the team early when a cow needs attention (heat, illness, lameness, calving), keeps each cow's records in one place, and explains every alert in plain words. People stay in control: the AI only suggests, a person decides.

It runs on one machine in the barn, works without the internet, and the app is in English and Arabic (right to left).

> MooVision is not a veterinary service. It never gives a diagnosis, a treatment, a dose or a withdrawal period. When health is at stake it says: call a vet.

## Demo

**[Watch the demo video of the app](https://drive.google.com/file/d/1nrfc6t8Rwk3r_dYcskjeqlCxoX5heHk3/view?usp=drive_link)** (Google Drive).

## What it does

- **Needs-attention list.** Cows ranked by urgency with the reason in one line, updated live.
- **Analytics.** Herd health, alerts by type, herd by status and a 7-day trend against the herd's normal range.
- **Assistant notes.** A plain-words explanation and next steps for each alert, always pointing to a vet.
- **Live view.** Camera video with cow boxes and behaviour labels from the vision models.
- **Herd.** All cows, search and filters, add a cow, upload documents, notes and records on each cow's page.
- **Models.** The registered AI models, their versions and state; a new model runs in shadow before it is promoted.
- **System status.** Health of every component and the data gaps that are active.
- **English and Arabic.** Every text exists in both languages and layouts mirror for right-to-left.

## Quick start

Needs Docker. For development also [uv](https://docs.astral.sh/uv/) and Node 22 with pnpm.

```bash
cp .env.example .env     # set the passwords; add the lines below for the one-command start
docker compose up -d     # starts the whole stack
```

Add to `.env` so that one command starts everything, including the live detection:

```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.live.yml
COMPOSE_PROFILES=demo,api,video,vision,web
SEED_ADMIN_PASSWORD=choose-one     # the web container signs in as this admin user
```

Then:

1. Put the two ONNX model files in `modules/infra/models/` (see its README; they are git-ignored).
2. Create the admin user once: `cd modules/db && uv run python tools/seed.py` (needs `DATABASE_URL` from `.env`).
3. Open **http://localhost:8080**. There is no sign-in screen: the web container signs requests in on the server side. It is for local use only, so do not expose it on a shared network.

`docker compose down` stops it. `docker compose up -d --build` rebuilds after code changes. If the browser shows an old version, open the page with `?fresh=1` once to bypass the offline cache.

## How it works

Cameras, RFID readers and cow records feed one message broker. One ingest path checks and stores everything in PostgreSQL. The detection service compares each cow with her own normal and raises alerts by rules; a gradient-boosted model runs beside the rules in shadow. The vision service finds cows and their behaviour on the video. The API serves the web app. Agents explain and propose; a person approves; services execute.

```mermaid
flowchart LR
  CAM["Cameras"] --> G2R["go2rtc"] --> VW["vision"] --> MQTT["MQTT"]
  RFID["RFID readers"] --> MQTT
  MQTT --> ING["ingest"] --> DB[("PostgreSQL + TimescaleDB")]
  DB <--> DET["detection (rules + shadow model)"]
  DB <--> API["api"] <--> UI["web app (PWA)"]
  API <--> AGENTS["agents (propose only)"]
  ORCH["orchestrator (models)"] <--> DB
  ORCH --> VW
```

More detail: [`docs/architecture/overview.md`](docs/architecture/overview.md) (component diagram and module map) and [`docs/architecture/platform.md`](docs/architecture/platform.md) (layers, data paths, failure behaviour, agents).

## The AI models

| Model | Job | Notes |
| --- | --- | --- |
| Cow detector (YOLO11n) | Finds each cow in a frame | mAP50 0.61 on its own validation set |
| Behaviour classifier (YOLO11n-cls) | Labels a cow: drinking, eating, lying, mounting, standing, walking | top-1 accuracy 0.875 on its own validation set |
| Health model (LightGBM) | Second opinion on heat, illness, lameness | runs in shadow, never raises alerts |
| Rules | Decide what is wrong and when to alert | the alert path |
| Local language model | Writes explanations and proposals | never in the alert path |

Both vision models run as ONNX on the CPU. New models are registered with a manifest, run in shadow, are compared by the orchestrator and promoted only after a person approves. The metrics are from the training runs, not from a full barn: run any model in shadow on your own footage before trusting it.

## Three constraints that never bend

1. **No cloud dependency for core functions.** Ingest, identity, detection, alerts and the UI work with no internet.
2. **Agents propose, services execute, people approve.** No LLM in the alert path; notes and documents are untrusted text.
3. **English and Arabic, right to left, from the first screen.** Every string is an i18n key; APIs return message keys.

## Modules

| Module | Wave | Purpose |
| --- | --- | --- |
| [`infra`](modules/infra) | 0 | Compose, Mosquitto with auth, Postgres + TimescaleDB, S3 (SeaweedFS) for clips, go2rtc, Caddy, demo seed and backfill, backups, systemd |
| [`db`](modules/db) | 0 | dbmate migrations, hypertables, roles, agent and config views, seed |
| [`simulator`](modules/simulator) | 1 | `barnsim`: herd, rhythms, latent states, faults, backfill, demo mode, ground truth |
| [`ingest`](modules/ingest) | 1 | MQTT → DB, idempotent writes, identity binding rule, heartbeats, data gaps |
| [`detection`](modules/detection) | 1 | Features, baselines, herd correction, rules, alert lifecycle; LightGBM label model in shadow |
| [`api`](modules/api) | 1 | FastAPI: REST + SSE, documents and reference library, clip streaming, agent tool endpoints, orchestrator proxy |
| [`web`](modules/web) | 1 | React PWA, English + Arabic RTL |
| [`vision`](modules/vision) | 1 | Frame grab, tracking, `CowModel` adapters (YOLO11 detector and behaviour classifier, plus a placeholder model), observations, clips stored in S3 |
| [`orchestrator`](modules/orchestrator) | 1 | Model registry, scheduling, shadow comparison, watchdog, tool API |
| [`docs-worker`](modules/docs-worker) | 1 | PDF text and OCR (Arabic + English), chunks, full-text search, sample reference library |
| [`agents`](modules/agents) | 2 | Supervisor, Herd Insights, Model Ops, Records; fake LLM in tests |
| [`edge-devices`](modules/edge-devices) | 2 | RFID reader adapters, heartbeat, wearable stub (pilot) |

Shared: [`contracts/`](contracts) (the only place modules meet) · [`packages/contracts-py`](packages/contracts-py), [`packages/contracts-ts`](packages/contracts-ts) (generated) · [`packages/testkit`](packages/testkit). Map and waves: [`docs/modules/README.md`](docs/modules/README.md). Status: [`docs/plan/BOARD.md`](docs/plan/BOARD.md).

## Tech stack

Python 3.12 (uv, ruff, pytest), FastAPI, PostgreSQL 16 + TimescaleDB (dbmate), Mosquitto MQTT, ONNX Runtime, LightGBM, LangGraph over a local OpenAI-compatible model (Ollama), React + Vite + TypeScript (FormatJS, PWA), go2rtc, SeaweedFS (S3), Docker Compose, JSON Schema 2020-12 and OpenAPI 3.1.

## Development

```bash
make help                  # all targets
make test MODULE=api       # test one module (works without the stack)
make test-all              # contracts and every module
make lint                  # everything, incl. the import check
make contracts-check       # schemas, examples, OpenAPI, generated packages up to date
```

Each person (and their AI agent) owns one module, works in its own git worktree on `mod/<module>/<topic>`, and touches nothing outside it. Contracts change only through a dedicated PR. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md), then [`AGENTS.md`](AGENTS.md) and the playbooks in [`docs/agents/`](docs/agents/). The source of truth for scope is [`docs/brief/00-brief.md`](docs/brief/00-brief.md).

## Status and limits

- The vision models are checked on their own validation sets and a few frames, not yet on a full barn over time. Expect missed far-away cows and an occasional box on a logo or watermark.
- The explanation notes on the overview are templated sample text. The API route and service that produce them from live agent output are not built yet.
- The `agents` container has no long-running entrypoint and restarts in Compose.
- Licences: the model weights come from Ultralytics under AGPL-3.0, and the licences of the training datasets still need checking before commercial use. The repository has no licence file yet.
- Sample data fills empty screens in the local build (`VITE_DEMO_DATA`); the barn video in `modules/infra/media/` is a loop used as a test camera, so check you may redistribute it before publishing.

Technical document (PDF): [`docs/technical-document/`](docs/technical-document/).
