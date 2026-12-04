# Modules

Twelve modules, each owned by one person (and their AI agent) at a time. A module depends only on `contracts/`, `packages/*` and external infrastructure. **No module imports another module** (`make check-imports`).

## Dependency graph

Solid arrows: build/test-time dependency. Dotted arrows: runtime contract (MQTT, HTTP, DB) — never code.

```mermaid
flowchart TB
  subgraph W0["Wave 0 — foundation"]
    C[contracts/]
    PY[packages/contracts-py]
    TS[packages/contracts-ts]
    TK[packages/testkit]
    DB[db]
    INFRA[infra]
  end
  subgraph W1["Wave 1 — fully parallel, each with fakes"]
    SIM[simulator]
    ING[ingest]
    DET[detection]
    API[api]
    WEB[web]
    VIS[vision]
    ORCH[orchestrator]
    DOCS[docs-worker]
  end
  subgraph W2["Wave 2"]
    AG[agents]
    EDGE[edge-devices]
  end
  C --> PY & TS
  PY --> TK
  PY --> SIM & ING & DET & API & VIS & ORCH & DOCS & AG & EDGE
  TK --> SIM & ING & DET & API & VIS & ORCH & DOCS & AG & EDGE & DB
  TS --> WEB
  SIM -.MQTT.-> ING
  VIS -.MQTT.-> ING
  EDGE -.MQTT.-> ING
  ING -.DB.-> DET
  DET -.DB + NOTIFY.-> API
  API -.HTTP.-> WEB
  API -.HTTP tools.-> AG
  ORCH -.HTTP tools.-> AG
  ORCH -.DB config views.-> VIS
  API -.DB.-> DOCS
  DB -.schema.-> ING & DET & API & VIS & ORCH & DOCS
  INFRA -.broker, DB server.-> ING
```

## Parallel waves

| Wave | Modules | Starts with | Integrates when |
| --- | --- | --- | --- |
| **0** (this scaffold + one person) | `contracts`, `db`, `infra`, `packages/*` | done in scaffold: contracts v1, migrations, compose | `make up` green, migrations applied |
| **1** (fully parallel) | `simulator`, `ingest`, `detection`, `api`, `web`, `vision`, `orchestrator`, `docs-worker` | fakes: `FakeBroker`, `contracts/examples`, `migrated_database`, Prism mock server, sim truth | each reaches `ready for integration` on the board |
| **2** | `agents` (fake LLM + stubbed tools now; real when `api` tool routes and `orchestrator` exist), `edge-devices` (pilot) | stubs | `api` and `orchestrator` tool APIs are `ready for integration` |
| **Integration milestone** | end to end through the simulator | — | tracked in [`../plan/BOARD.md`](../plan/BOARD.md): five scripted events appear as ranked alerts with evidence, and pulling a camera produces a banner with no false alerts |

## Module table

| Module | Wave | Owns / produces | Consumes | Runs standalone using |
| --- | --- | --- | --- | --- |
| `infra` | 0 | compose, configs, backup/restore | none | `make up` |
| `db` | 0 | dbmate migrations, seed, views | none | a throwaway Postgres container |
| `simulator` | 1 | MQTT messages (obs, reader, sensor, status, truth), herd CSV | broker only | broker alone, or dry-run JSON lines |
| `ingest` | 1 | time-series and event rows, `system_health`, `data_gap` | MQTT, DB | fixture messages from `contracts/examples` |
| `detection` | 1 | `cow_feature_1min`, `alert`, `NOTIFY alert_changed` | DB | DB seeded from `testkit` fixtures |
| `api` | 1 | HTTP contract | DB, orchestrator tool API | test DB; orchestrator stub |
| `web` | 1 | UI | HTTP contract only | Prism mock from `openapi.yaml` |
| `vision` | 1 | `cow.observation.v1`, clips, `clip` rows | go2rtc RTSP, config views | looped video; mock adapter needs no video |
| `orchestrator` | 1 | `model_registry`, `signal_binding`, schedules, tool API | DB, MQTT | fake models and a test DB |
| `docs-worker` | 1 | `doc_chunk`, extraction status | DB, document files | sample PDFs and images in `fixtures/` |
| `agents` | 2 | `agent_run`, `agent_proposal` (via tools), citations | API tools, orchestrator tools, LLM | fake LLM + stubbed tools; golden evals |
| `edge-devices` | 2 | reader and device MQTT messages | MQTT | simulated serial/TCP reader |

New module: `make module-new NAME=<name>`, then add it here, to the board, CI and CODEOWNERS.
