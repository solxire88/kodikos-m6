# Database contract

PostgreSQL 16 + TimescaleDB, one database. Structure is defined by SQL migrations in `modules/db/migrations/` (dbmate). **This file is the contract** for who may read and write what. A module touching a table not listed for it here is a bug.

Conventions (brief 4): every table has `site_id`; every time-series row has `source` (`real`|`sim`), event time `ts` and `ingest_ts`; all times are `timestamptz` in UTC; records are append-only events (corrections add rows); deletes of notes and documents are soft.

## Roles

| Role | Used by | Grants |
| --- | --- | --- |
| `barn_migrator` | `db` (dbmate) | owner of all objects |
| `barn_api` | `api` | read all app tables; write rows marked **api** below |
| `barn_ingest` | `ingest` | write rows marked **ingest**; read `cow_tag`, `device`, `reader`, `zone`, `camera` |
| `barn_detection` | `detection` | read time series, records and `alert_suppression`; write rows marked **detection**; **no access to `sim_truth`** |
| `barn_vision` | `vision` | read `cfg_v_*` views; write `clip` |
| `barn_orchestrator` | `orchestrator` | read `cfg_v_*`, `track_obs`, `reader_event`, `clip`; write rows marked **orchestrator** |
| `barn_agent_ro` | `api` agent-tool endpoints, `agents` | read **only** `agent_v_*` views; insert `agent_run`, `agent_citation`, `briefing` |
| `barn_docs_worker` | `docs-worker` | read `cow_document`, `cow_note`; write `doc_chunk`, `cow_document.extraction_status` |

Passwords come from env at deploy time; migrations create roles `NOLOGIN` and `infra` sets `LOGIN PASSWORD` from env.

## Tables (writer ⇒ readers)

| Group | Table | Writer | Readers | Notes |
| --- | --- | --- | --- | --- |
| Infrastructure | `site`, `camera`, `reader`, `zone`, `device` | **api** (config), `db` seed | all | `zone.reader_id` is the camera-to-reader binding |
| Cows and records | `cow`, `cow_group`, `cow_tag`, `device_assignment`, `cow_status_event` | **api** (incl. CSV import), `db` seed | all except vision | tags and wearable assignments have `valid_from`/`valid_to` |
| | `repro_event`, `health_event`, `milk_record` | **api** | detection, api, agents (views) | append-only, `author_id`, `entry_source` (`manual`,`import`,`agent_confirmed`) |
| | `alert_suppression` | **api** | detection | structured mute with end date; notes never suppress alerts |
| Notes and documents | `cow_note`, `cow_note_revision`, `cow_document` | **api** | docs-worker, agents (views) | `agent_visible` default true; `category = 'reference'` means a reference-library document with no cow (`cow_id` NULL), and only those have no cow |
| | `doc_chunk` | **docs-worker** | api, agents (views) | `simple` FTS vector + trigram |
| Time series (hypertables) | `reader_event`, `track_obs`, `sensor_reading`, `system_health`, `data_gap` | **ingest** | detection, api, orchestrator | idempotent unique keys, see migration |
| | `cow_feature_1min` | **detection** (feature builder) | api, agents (views) | has `coverage` 0..1; missing is no row, never zero |
| | `cow_feature_1h`, `cow_feature_1d` | continuous aggregates | api, detection | |
| Decisions | `alert` | **detection** (create, update score/close); **api** (status: acknowledged) | api, agents (views) | `NOTIFY alert_changed, '<alert_id>'` on insert/update |
| | `alert_feedback` | **api** | detection | labels: confirmed, false_alarm, vet_called |
| | `clip` | **vision** | api, orchestrator | content-addressed file path + SHA-256 |
| | `model_registry`, `signal_binding`, `model_schedule` | **orchestrator** | vision (via `cfg_v_*`), api | |
| | `agent_proposal` | **orchestrator** (model actions), **api** (record drafts, approve/reject) | api, orchestrator | statuses: proposed → approved/rejected → applied |
| | `agent_run`, `agent_citation`, `briefing` | **agents** | api | every tool call and retrieval logged |
| App | `app_user`, `audit_log` | **api** | api | |
| Sim | `sim_truth` | **ingest** (sim topic only) | simulator tests, evaluation scripts | **detection must not read** |

Private tables: a module may own tables prefixed with its short name (`det_`, `orch_`, `ing_`) for internal state. They are created through `modules/db` migrations, listed in that module's `CONTRACTS.md`, and nobody else reads them.

## NOTIFY channels

| Channel | Payload | Sender | Listener |
| --- | --- | --- | --- |
| `alert_changed` | alert id (text) | trigger on `alert` | `api` (forwards to SSE) |
| `proposal_changed` | proposal id | trigger on `agent_proposal` | `orchestrator` (applies approved), `api` |
| `document_pending` | document id | trigger on `cow_document` insert | `docs-worker` (also polls with `SKIP LOCKED`) |

Views: see [`views.md`](views.md).
