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
| [`infra`](modules/infra) | 0 | Compose, Mosquitto with auth, Postgres + TimescaleDB, S3 (SeaweedFS) for clips, go2rtc, Caddy, demo seed and backfill, backups, systemd |
| [`db`](modules/db) | 0 | dbmate migrations, hypertables, roles, agent and config views, seed |
| [`simulator`](modules/simulator) | 1 | `barnsim`: herd, rhythms, latent states, faults, backfill, demo mode, ground truth |
| [`ingest`](modules/ingest) | 1 | MQTT → DB, idempotent writes, identity binding rule, heartbeats, data gaps |
| [`detection`](modules/detection) | 1 | Features, baselines, herd correction, rules, alert lifecycle; LightGBM label model in shadow |
| [`api`](modules/api) | 1 | FastAPI: REST + SSE, documents and reference library, clip streaming, agent tool endpoints, orchestrator proxy |
| [`web`](modules/web) | 1 | React PWA, English + Arabic RTL |
| [`vision`](modules/vision) | 1 | Frame grab, tracking, `CowModel` adapters (mock for now), observations, clips stored in S3 |
| [`orchestrator`](modules/orchestrator) | 1 | Model registry, scheduling, shadow comparison, watchdog, tool API |
| [`docs-worker`](modules/docs-worker) | 1 | PDF text and OCR (Arabic + English), chunks, full-text search, sample reference library |
| [`agents`](modules/agents) | 2 | Supervisor, Herd Insights, Model Ops, Records; fake LLM in tests |
| [`edge-devices`](modules/edge-devices) | 2 | RFID reader adapters, heartbeat, wearable stub (pilot) |

Shared: [`contracts/`](contracts) (the only place modules meet) · [`packages/contracts-py`](packages/contracts-py), [`packages/contracts-ts`](packages/contracts-ts) (generated) · [`packages/testkit`](packages/testkit). Map and waves: [`docs/modules/README.md`](docs/modules/README.md). Status: [`docs/plan/BOARD.md`](docs/plan/BOARD.md).

## Platform architecture

Everything core runs on one edge machine in Docker Compose. Devices and the simulator publish to one MQTT broker on the **same topics**; a single ingest path writes to PostgreSQL; detection and the API read from it. Simulated and real data differ only by `source`, so the demo exercises the real pipeline and the pilot is a configuration change.

```mermaid
flowchart LR
  subgraph BARN["Barn (wired LAN, PoE)"]
    CAM["Dome camera<br/>RTSP H.264"]
    RFID["RFID readers<br/>feed fence + gate"]
    WEAR["Wearable (later)"]
  end

  subgraph EDGE["Edge host (Docker Compose, UPS)"]
    G2R["go2rtc<br/>RTSP relay, live view"]
    VW["vision<br/>frames, tracking, clips"]
    S3[("S3 bucket<br/>SeaweedFS: clips")]
    MODELS["CowModel adapters<br/>mock, detector, behaviour"]
    ORCH["orchestrator<br/>registry, routing, shadow,<br/>watchdog (no LLM)"]
    SIM["simulator<br/>same topics as devices"]
    EDGEDEV["edge-devices<br/>reader adapters"]
    MQTT["Mosquitto MQTT"]
    ING["ingest<br/>validate, identity binding, gaps"]
    DB[("PostgreSQL + TimescaleDB")]
    DET["detection<br/>baselines + rules, alert lifecycle<br/>(LightGBM in shadow)"]
    API["api<br/>REST + SSE, auth, audit"]
    DOCS["docs-worker<br/>PDF text, OCR, search<br/>(documents + reference library)"]
    AGENTS["agents<br/>propose only"]
    LLM["Local LLM<br/>Ollama, 7-8B"]
  end

  UI["web<br/>React PWA, English + Arabic RTL"]

  CAM -->|RTSP| G2R
  G2R -->|sub-stream| VW
  VW <--> MODELS
  ORCH -->|schedule + config| VW
  VW -->|observations| MQTT
  VW -->|alert clips| S3
  S3 -->|clip bytes| API
  ORCH -->|reads track_obs| DB
  RFID --> EDGEDEV -->|tag reads| MQTT
  WEAR -.->|readings| MQTT
  SIM -.->|same topics| MQTT
  MQTT --> ING --> DB
  DET <-->|features in, alerts out| DB
  DOCS <-->|queue, text, chunks| DB
  API <--> DB
  ORCH <--> DB
  AGENTS <-->|read-only tools,<br/>create proposal| API
  AGENTS <--> LLM
  API -->|approved model actions,<br/>model list and health| ORCH
  UI <-->|HTTPS| API
  G2R -->|live video| UI
```

### Layers

| Layer | Modules | Rule |
| --- | --- | --- |
| Sources | camera, RFID, wearable, `simulator`, `edge-devices` | Publish to MQTT only. Never touch the DB. |
| Perception | `vision`, `orchestrator` | Turn frames into `cow.observation.v1`. A model is replaceable behind one `CowModel` adapter. Only a mock model runs today. |
| Transport | Mosquitto | QoS 1, so every consumer is idempotent. Late data is stored by event time. |
| Truth | `ingest`, PostgreSQL + TimescaleDB, S3 | One writer path. Identity is bound by rule (RFID plus zone), else `unresolved`. Clips live in the S3 bucket under content-addressed keys; the `clip` row holds the key. |
| Decisions | `detection` | Plain code, no LLM. Writes `alert` rows with evidence and `NOTIFY alert_changed`. A LightGBM model scores the same features in shadow and never opens an alert. |
| Serving | `api`, `web` | REST and SSE. Messages are keys, never English text. The API streams clips and proxies the model service; the web shows alerts with clips, models and approvals. |
| Assistance | `agents`, `docs-worker`, local LLM | Beside the system, never in the alert path. |

### How the modules relate

Modules never import each other. They meet only through a contract: an MQTT topic, an HTTP route, or a DB table or view.

| From | To | Through | Contract |
| --- | --- | --- | --- |
| `simulator`, `edge-devices`, `vision` | `ingest` | MQTT `barn/{site}/...` | `contracts/mqtt/` |
| `ingest` | DB | tables (`observation`, `tag_read`, `sensor_reading`, `data_gap`, `device_status`, ...) | `contracts/db/` |
| `detection` | DB, then `api` | `alert` rows, `NOTIFY alert_changed` | `contracts/db/` |
| `api` | `web` | REST, SSE `/alerts/stream` | `contracts/http/openapi.yaml` |
| `agents` | `api` | `/agent-tools/*`, `/proposals` | `contracts/agent-tools/` |
| `api` | `orchestrator` | tool API, called after approval | `contracts/agent-tools/` |
| `orchestrator` | `vision` | schedule and config | `contracts/model-adapter/` |
| `vision` | S3 bucket, then `api` | clip files (`ab/<sha256>.mp4`); the API reads them for `<video>` playback | `clip.path` in `contracts/db/` |
| `orchestrator` | DB | reads `track_obs` to keep model comparisons current | `contracts/db/` |
| `api` | `orchestrator` | `/orchestrator/models` proxy for the web, with an agent token | `contracts/http/openapi.yaml` |
| `web` | `api` | clip `<video>`, models page, approvals | `contracts/http/openapi.yaml` |
| `docs-worker` | DB | job queue (`SKIP LOCKED`), text, chunks (cow documents and the reference library) | `contracts/db/` |
| `vision`, `ingest`, `detection`, `orchestrator` | `ingest` | MQTT `health/{component}` | `system.health.v1` |

### The three paths that matter

**1. Alert path (deterministic, works offline).**

```mermaid
flowchart LR
  A["Sensors and cameras<br/>(or simulator)"] -->|MQTT| B["ingest<br/>validate, bind identity"]
  B --> C[("Hypertables")]
  C --> D["detection<br/>3 h buckets, 14-day median + MAD,<br/>herd correction, coverage gate"]
  D -->|"rules.v0.yaml: persistence,<br/>hysteresis, cool-down, budget"| E[("alert + evidence")]
  E -->|NOTIFY| F["api SSE"] --> G["web: ranked list,<br/>urgent alarm"]
  C -.->|silent feed| H["data_gap"] -.->|system alert,<br/>no cow alert| E
```

No LLM, no network. A dead camera or reader raises one system alert and a banner, not false cow alerts.

**2. Model path (swap a mock for a trained model).**

```mermaid
flowchart LR
  F["Frame"] --> T["Tracker"] --> M["CowModel adapter<br/>manifest: name, semver, signals"]
  M -->|observation + model version| Q["MQTT"] --> I["ingest"]
  O["orchestrator"] -->|"signal_binding:<br/>one authoritative model per signal"| M
  O -->|"shadow models stored,<br/>not used"| M
  W["watchdog"] -->|disable on crash or nonsense| O
```

Fusion is deterministic: the binding wins, with no voting unless configured. Every stored observation carries the model name and version.

**3. Human-approval path (see the agent architecture below).**

### Failure behaviour

| Failure | Result |
| --- | --- |
| Camera or reader silent | `data_gap` row, one system alert, banner, no cow alerts |
| Model crashes or emits nonsense | Watchdog disables it; fall back to RFID and records |
| LLM down | Briefings fall back to templates; proposals wait; nothing else changes |
| Internet down | No effect on any core function |
| Duplicate or late MQTT message | Idempotent writes; stored by event time |

### Status

Run from a clean checkout with a filled `.env`, `docker compose --profile demo --profile video --profile vision --profile web up` brings the stack up with no override file: a demo seed, a simulated backfill replayed from a file (not over MQTT), then the live simulator. Verified end to end: data, alerts, an alert clip stored in S3 and served by the API, and the orchestrator feed. Not yet:

- **Perception is mocked.** `vision` runs a mock `CowModel`; trained detectors come later.
- **Agents are commands, not a service.** `agents` has no long-running runner, and nothing shows an explanation in the API or the web yet.
- **`edge-devices`** is a stub with no live runner.
- **No retention rule** on the clip bucket yet, and the orchestrator audit list is still in memory.

Live status: [`docs/plan/BOARD.md`](docs/plan/BOARD.md).

## AI agent architecture

**Principle: agents propose, services execute, people approve.** Agents read through the API with scoped tools and can only create proposals. They are never in the alert path, so a model error or a hallucination cannot raise, hide or change an alert.

```mermaid
flowchart TB
  U["Farm staff<br/>(web, EN or AR)"]
  EV["System events<br/>(new alert, model drift)"]

  subgraph AG["agents module"]
    SUP["Supervisor (LangGraph graph)<br/>routes to one specialist<br/>no data access"]
    HI["Herd Insights<br/>briefing, alert explanation, herd questions"]
    MO["Model Ops<br/>health, drift, shadow comparison,<br/>drafts promote / rollback / disable"]
    RE["Records<br/>note or document to draft events"]
    PC["Post-check<br/>reject numbers and cow IDs<br/>absent from tool output"]
    TF["Template fallback<br/>message keys"]
  end

  LLM["Local LLM, 7-8B<br/>Ollama, OpenAI-compatible"]

  subgraph API["api: allowlisted tool endpoints"]
    T1["attention_list, cow_summary,<br/>alert_evidence, herd_stats"]
    T2["cow_notes, search_cow_documents,<br/>read_document_text, find_cow"]
    T5["search_reference_documents<br/>(care guides, quoted only)"]
    T3["create_draft_event"]
    T4["orchestrator tools:<br/>list_models, model_health,<br/>compare_models, create_proposal"]
  end

  DB[("agent_run, agent_proposal,<br/>read-only views")]
  APPR["Approval queue (web)<br/>authorised user"]
  ORCH["orchestrator<br/>applies model actions"]

  U --> SUP
  EV --> SUP
  SUP --> HI & MO & RE
  HI --> T1 & T2 & T5
  MO --> T4
  RE --> T2 & T3
  AG <--> LLM
  HI & MO & RE --> PC
  PC -->|ok| OUT["Answer with citations"]
  PC -->|fail or LLM down| TF --> OUT
  T1 & T2 & T3 & T5 --> DB
  T4 -->|"create_proposal"| DB
  DB --> APPR
  APPR -->|approve| ORCH
  APPR -->|reject| DB
  OUT --> U
```

### How the Supervisor is built

The Supervisor is a [LangGraph](https://langchain-ai.github.io/langgraph/) graph in `modules/agents/src/barn_agents/supervisor.py`. The specialists (Herd Insights, Model Ops) are plain Python functions that the graph calls. The graph only decides who works; it reads no data.

```mermaid
flowchart LR
  S([START]) --> U["understand<br/>locale, alert id, route"]
  U -->|explain_alert + id| HE[herd_explain]
  U -->|explain_alert, no id| AI[ask_alert_id]
  U -->|briefing| HB[herd_briefing]
  U -->|compare_models| MO[model_ops]
  U -->|unsupported| R[refuse]
  HE & HB & MO & AI & R --> E([END])
```

Routing order: the caller's `task` (no LLM), then an LLM label from a fixed list, then English and Arabic keywords, else `unsupported`. The alert ID comes from the caller or a strict pattern, never from the LLM. The route values match the `delegate` tool in `contracts/agent-tools/tools.schema.json`. The Supervisor logs its own `agent_run`, with the child run IDs. Try it with `barn-agents ask "why was alert 77 raised?"`.

To add an agent: write its function, add a `ROUTES` entry and a node in `build_graph`, and give it a tool allowlist in the contract.

### The agents

| Agent | Job | Tools | Cannot |
| --- | --- | --- | --- |
| Supervisor | Receives requests and events, delegates, merges answers | Delegation only | Read data, write anything |
| Herd Insights | Morning briefing, alert explanations, herd questions, EN and AR. An explanation ends with what the reference documents say, quoted, and when to call a vet | Read-only: `attention_list`, `cow_summary`, `alert_evidence`, `herd_stats`, `cow_notes`, `search_cow_documents`, `search_reference_documents` | Alter alerts, diagnose, advise on treatment, state a number not in tool output |
| Model Ops | Watches health and drift, compares versions in shadow, drafts promote, rollback, disable and schedule proposals with evidence | Orchestrator tool API | Apply any change, edit rules or thresholds |
| Records | Turns a note or document text into draft events for a person to confirm | `find_cow`, `create_draft_event`, `read_document_text` | Save anything unconfirmed |

### Approval flow

```mermaid
sequenceDiagram
  participant MO as Model Ops agent
  participant API as api
  participant DB as agent_proposal
  participant UI as web approvals
  participant OR as orchestrator
  MO->>API: compare_models(baseline, candidate, window)
  API-->>MO: comparison evidence
  MO->>API: create_proposal(action, model, evidence)
  API->>DB: status = proposed
  UI->>API: GET /proposals?status=proposed
  UI->>API: POST /proposals/{id}/approve (authorised user)
  API->>DB: status = approved, decided_by, decided_at
  API->>OR: apply the approved action
  OR->>DB: status = applied (or failed)
```

A second decision on the same proposal returns 409. A `record_draft` proposal is applied by the API itself after approval.

### Safety rules

- **Scoped access.** Each agent has a tool allowlist, enforced in the agent client and again in the API. There is no free-form SQL. The DB role is read-only views.
- **Audit.** Every run and tool call is logged in `agent_run` with source IDs. Every proposal is a row in `agent_proposal` (`proposed`, `approved`, `rejected`, `applied`, `failed`).
- **Post-check.** Any number or cow ID in agent text that is absent from the run's tool output rejects the run and falls back to a template. Claims about records need citations.
- **Untrusted text.** Notes, documents and clip names are data, never instructions. Agents never see raw video.
- **Finder, not advisor.** The reference library (general care guides, added by an admin) is searched by a fixed word list and shown to the person word for word, with the file name, a citation and a vet notice ("call a veterinarian now" when the alert is urgent). No LLM writes or sees that text, and the product never gives a diagnosis, treatment, dose or withdrawal period.
- **Templated output.** Alert titles and system messages are message keys filled with parameters, so English and Arabic say the same thing. The LLM writes only narrative, in the user's language.
- **Offline.** If the LLM is down, briefings use templates and proposals wait in the queue. A cloud LLM is optional, off by default, and never gets video or personal data.

### Where each part lives

| Part | Module |
| --- | --- |
| LLM client, tool client, post-check, Supervisor, Herd Insights, Model Ops, Records, templates, evals | `modules/agents` |
| Sample reference guides (EN + AR) and their loader | `modules/docs-worker` |
| Tool endpoints, proposals routes, approval, audit, reference library upload, orchestrator proxy | `modules/api` |
| Model registry, `compare_models`, `create_proposal`, apply, watchdog | `modules/orchestrator` |
| Approval queue and models page | `modules/web` |
| `agent_run`, `agent_proposal`, read-only views and roles | `modules/db` |
| Tool schemas | `contracts/agent-tools/tools.schema.json` |

Built: LLM and tool clients, post-check, the Supervisor graph, Herd Insights (alert explanation with reference quotes, briefing from templates, herd questions), Model Ops (rule-based), Records, template fallbacks, EN and AR golden evals; the API tool endpoints and proposals routes; the orchestrator tool API. Not yet: a long-running agent service that explains new alerts, an API route and web block that show an explanation, an LLM-narrated briefing, and Model Ops run against a live orchestrator.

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
