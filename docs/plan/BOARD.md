# Module status board

Update your row when you claim, pause, or finish a module (`make board` prints it). Statuses: `not started`, `in progress`, `ready for integration`, `done`.

| module | wave | status | owner | branch or PR | last updated | notes |
| --- | --- | --- | --- | --- | --- | --- |
| contracts | 0 | not started | @TODO-owner | chore/scaffold | 2026-12-04 | v1 drafted by scaffold (schemas, OpenAPI 0.1, tools, DB); needs team review |
| infra | 0 | not started | @TODO-owner | | 2026-12-04 | compose + Mosquitto auth scaffolded |
| db | 0 | not started | @TODO-owner | | 2026-12-04 | 3 migrations scaffolded and tested up/down/up |
| simulator | 1 | not started | @TODO-owner | | 2026-12-04 | |
| ingest | 1 | not started | @TODO-owner | | 2026-12-04 | |
| detection | 1 | not started | @TODO-owner | | 2026-12-04 | |
| api | 1 | not started | @TODO-owner | | 2026-12-04 | |
| web | 1 | not started | @TODO-owner | | 2026-12-04 | |
| vision | 1 | not started | @TODO-owner | | 2026-12-04 | |
| orchestrator | 1 | in progress | @TODO-owner | mod/orchestrator/phase-2 | 2026-12-04 | phases 1-2: registry, bindings, schedule budget, shadow comparison, health and watchdog, Model Ops tool API on :8100, proposals in agent_proposal applied on approval; registry still in memory, no MQTT yet, phase-2 SQL not run on a real DB |
| docs-worker | 1 | not started | @TODO-owner | | 2026-12-04 | |
| agents | 2 | not started | @TODO-owner | | 2026-12-04 | starts on fake LLM + stubbed tools |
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
