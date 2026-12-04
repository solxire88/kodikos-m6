# Module status board

Update your row when you claim, pause, or finish a module (`make board` prints it). Statuses: `not started`, `in progress`, `ready for integration`, `done`.

| module | wave | status | owner | branch or PR | last updated | notes |
| --- | --- | --- | --- | --- | --- | --- |
| contracts | 0 | not started | @TODO-owner | chore/scaffold | 2026-12-04 | v1 drafted by scaffold (schemas, OpenAPI 0.1, tools, DB); needs team review |
| infra | 0 | not started | @TODO-owner | | 2026-12-04 | compose + Mosquitto auth scaffolded |
| db | 0 | ready for integration | @solxire88 | mod/db/seed-and-roles | 2026-12-04 | seed (40 cows, mock model, admin), role/NOTIFY/time-series tests; grant fix migration |
| simulator | 1 | ready for integration | @solxire88 | mod/simulator/v0 | 2026-12-04 | backfill/live/demo, faults, truth, records CSV, fixtures; 30-day backfill 133 s |
| ingest | 1 | ready for integration | @solxire88 | mod/ingest/v0 | 2026-12-04 | validation, idempotent batch writes, tag/wearable mapping, gate binding rule, gaps, plausibility, own health; 30-day backfill replay 128 s; backfill must use `--replay` (broker drops at full MQTT speed) |
| detection | 1 | ready for integration | @solxire88 | mod/detection/v0 | 2026-12-04 | features, baselines, herd correction, heat/illness/lameness/calving rules (versioned YAML), lifecycle (dedup, hysteresis, cool-down, budget, mutes), system alerts for outages; demo month: scripted heat, fever and lameness found |
| api | 1 | in progress | @TODO-owner | mod/api/phase-2 | 2026-12-04 | phases 1-2: auth, cows, notes, documents, CSV import, herd, alerts, SSE, system status |
| web | 1 | in progress | @TODO-owner | mod/web/live-view | 2026-12-04 | phases 1-3: login, overview, cow page, alert evidence and actions, status page, live alerts, banners, live view (go2rtc MSE, zone overlay); detections need a contract |
| vision | 1 | not started | @TODO-owner | | 2026-12-04 | |
| orchestrator | 1 | not started | @TODO-owner | | 2026-12-04 | |
| docs-worker | 1 | in progress | @TODO-owner | mod/docs-worker/phase-1 | 2026-12-04 | phase 1: SKIP LOCKED queue, text PDF and plain text extraction, note chunking |
| agents | 2 | in progress | @TODO-owner | mod/agents/phase-1 | 2026-12-04 | phase 1: LLM and tool clients, post-check, Herd Insights alert explanation, template fallbacks, EN + AR evals |
| edge-devices | 2 | not started | @TODO-owner | | 2026-12-04 | pilot |

## Integration milestone (end to end through the simulator)

| Check | Modules | Status |
| --- | --- | --- |
| `make up` + migrations + seed, all health checks green | infra, db | not started |
| Simulator backfill → ingest → 40 cows of data in hypertables | simulator, ingest, db | done (via `barn-ingest --replay`) |
| Five scripted events appear as ranked alerts with evidence | simulator, ingest, detection, api, web | detection done (heat 4112, illness 4124, lameness 4109, camera and reader outage as system alerts); api and web not checked |
| Live view with detections and zone overlay; identity bound/unresolved shown | vision, ingest, web | not started |
| Kill camera / reader ⇒ status banner, no false alerts | simulator, ingest, detection, web | detection done (one system alert per outage, no cow alerts); web banner not checked |
| Agent explanation cites notes and documents; Model Ops proposal approved in UI | agents, api, orchestrator, docs-worker, web | not started |
