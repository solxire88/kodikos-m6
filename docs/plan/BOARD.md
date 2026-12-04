# Module status board

Update your row when you claim, pause, or finish a module (`make board` prints it). Statuses: `not started`, `in progress`, `ready for integration`, `done`.

| module | wave | status | owner | branch or PR | last updated | notes |
| --- | --- | --- | --- | --- | --- | --- |
| contracts | 0 | not started | @TODO-owner | chore/scaffold | 2026-12-04 | v1 drafted by scaffold (schemas, OpenAPI 0.1, tools, DB); needs team review |
| infra | 0 | not started | @TODO-owner | | 2026-12-04 | compose + Mosquitto auth scaffolded |
| db | 0 | ready for integration | @solxire88 | mod/db/seed-and-roles | 2026-12-04 | seed (40 cows, mock model, admin), role/NOTIFY/time-series tests; grant fix migration |
| simulator | 1 | ready for integration | @solxire88 | mod/simulator/v0 | 2026-12-04 | backfill/live/demo, faults, truth, records CSV, fixtures; 30-day backfill 133 s |
| ingest | 1 | not started | @TODO-owner | | 2026-12-04 | |
| detection | 1 | not started | @TODO-owner | | 2026-12-04 | |
| api | 1 | in progress | @TODO-owner | mod/api/phase-1 | 2026-12-04 | phase 1: auth, cows, tags, events, timeline, notes, documents, CSV import |
| web | 1 | not started | @TODO-owner | | 2026-12-04 | |
| vision | 1 | not started | @TODO-owner | | 2026-12-04 | |
| orchestrator | 1 | not started | @TODO-owner | | 2026-12-04 | |
| docs-worker | 1 | not started | @TODO-owner | | 2026-12-04 | |
| agents | 2 | in progress | @TODO-owner | mod/agents/model-ops | 2026-12-04 | phase 1: LLM and tool clients, post-check, Herd Insights alert explanation, template fallbacks, EN + AR evals; Model Ops comparison and proposal (rule-based, stub tools) |
| edge-devices | 2 | not started | @TODO-owner | | 2026-12-04 | pilot |

## Integration milestone (end to end through the simulator)

| Check | Modules | Status |
| --- | --- | --- |
| `make up` + migrations + seed, all health checks green | infra, db | not started |
| Simulator backfill → ingest → 40 cows of data in hypertables | simulator, ingest, db | not started |
| Five scripted events appear as ranked alerts with evidence | simulator, ingest, detection, api, web | not started |
| Live view with detections and zone overlay; identity bound/unresolved shown | vision, ingest, web | not started |
| Kill camera / reader ⇒ status banner, no false alerts | simulator, ingest, detection, web | not started |
| Agent explanation cites notes and documents; Model Ops proposal approved in UI | agents, api, orchestrator, docs-worker, web | not started |
