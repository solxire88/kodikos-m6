# orchestrator — spec

Traces to `docs/brief/00-brief.md`: §3.1 (versioning, rollout, several models), §3.5 (model orchestrator, Model Ops tools, safety rules), §4.4 (bad predictions).

## Purpose

Deterministic model orchestrator: model registry and manifests, scheduling within the compute budget, shadow and canary comparison, health and drift counters, watchdog, tool API for Model Ops, and applying approved proposals.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Should | Agent layer: Supervisor, Herd Insights (briefing, alert explanation) and a Model Ops comparison report with approval queue |
| Should | Model and rule page with version, shadow comparison, false-alarm rate |

## Acceptance criteria

- [x] A model is registered only if its manifest validates against `model-manifest.schema.json`.
- [x] Watchdog disables a crashing or nonsensical model immediately, without waiting for an agent.
- [x] Approved proposals (and only approved ones) are applied; every change is audited (in memory; see known gaps).
- [x] `compare_models` returns per-signal agreement between two versions over a window.
- [x] Tool API responses validate against `tools.schema.json` result schemas.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) Registry: register manifest, state machine (registered → shadow → canary → live → disabled/retired)
- [ ] (Must) Signal binding: one authoritative model per signal; deterministic fusion. Done: one authoritative live model per signal, rebinding on promote and rollback. Not yet: fusing observations by binding. Bindings are saved to `signal_binding`
- [x] (Must) Schedule which model runs on which camera/zone at what fps, within a CPU budget
- [x] (Must) Health and drift counters; cow count vs RFID presence check
- [x] (Must) Watchdog: disable on crash or implausible output
- [x] (Must) Tool API (HTTP) for Model Ops: list_models, model_health, compare_models, run_replay_check, create_proposal
- [x] (Must) Apply approved proposals (`LISTEN proposal_changed`). `create_proposal` inserts an `agent_proposal` row; the listener (and a 30 s sweep) applies rows a person approved and writes back `applied` or `failed`. The SQL and the listener have not run against a real database yet
- [x] (Should) Shadow comparison report across two mock model versions (demo)
- [ ] (Should) Replay check against stored clips for model onboarding. Done: replay of stored observations against the manifest. Not yet: real clips (vision does not record them yet)
- [ ] (Cut) Automatic promotion without human approval (never)

## Standalone dev mode

Fake models are manifests in `fixtures/`; DB tests use `migrated_database`. The tool API is tested with FastAPI `TestClient` (or plain functions) without the agents module.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=orchestrator` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=orchestrator` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- **Phase 3: registry, bindings and schedules are in Postgres; the audit list is not.** With `DATABASE_URL`, `PgRegistryStore` (`store.py`) saves the whole registry to `model_registry`, `signal_binding` and `model_schedule` in one transaction after every change (register, approved proposal, watchdog), and `serve` loads it at start (an empty database is seeded with the two demo models; a restart keeps whatever was saved). Vision reads the result through `cfg_v_model_schedule`. Rows are never deleted: a model keeps its row with its state, a replaced binding gets `valid_to`, a schedule is switched off with `enabled`. Run for real against Postgres 16 as `barn_orchestrator`: seed, propose through the tool API, approve as the API does, applied on `NOTIFY`, restart kept the state. Observations (nothing feeds the orchestrator from MQTT) and the audit list are lost on restart.
- **When the database is down.** The watchdog disables in memory first, so a bad model stops at once; the next save writes the full state and repairs the database. An approved proposal that cannot be saved is undone in memory and stays `approved`, so the 30 s sweep retries it. A change the database refuses for good (a schedule for a camera that does not exist) is undone and the proposal ends `failed` with `registry.refused`.
- **Camera schedules need the camera row.** `model_schedule` has a foreign key to `camera`, so a `schedule` proposal for an unknown `cam_id` fails. Nothing creates cameras here.
- **Rollback order after a restart** is rebuilt from `model_registry.updated_at` (not stored as a sequence). Two models retired in the same transaction have no order between them.
- **Observations come from `track_obs`, not MQTT.** With `DATABASE_URL`, `feed.py` polls `track_obs` every 10 s (the orchestrator may read it; ingest writes it), rebuilds the per-frame `cow.observation.v1` from the rows and calls `record_observation`, so health, drift and comparisons see what the cameras produced. Memory keeps the newest 20 000 observations per model (about three hours at 2 fps), and a restart reloads the last hour. A model that is not registered or not running is counted and skipped. Not run against a live vision worker yet. The audit list is still in memory (no `audit_log` grant; that is a contract change).
- **The listener loop has no automated test** (run by hand against Postgres: `NOTIFY` applied a proposal within 4 s). SQL is covered by `tests/test_db_store.py`, which runs in CI with `TEST_DATABASE_URL`. `serve` starts with two simulated demo models.
- **Port:** the tool API now listens on 8100 (`TOOL_API_PORT`, older `ORCHESTRATOR_PORT` still read), where the API and agents expect it (`ORCHESTRATOR_URL`). It was 8001.
- **DB grants to settle with the db owner:** `barn_orchestrator` has no INSERT on `audit_log` and only `UPDATE (status, applied_at)` on `agent_proposal`, but the acceptance criteria want every applied change audited. The persistence layer will need an `audit_log` grant (contract change procedure).
- **Tool API is plain WSGI, no web framework**, served by `wsgiref` (single-threaded, fine for one agent, not for production). A token maps to an agent name (`AGENT_TOKEN_MODEL_OPS` -> `model_ops`). The route table comes from `tools.schema.json`; params and agent allowlists are checked against its `oneOf` branches. Checked end to end against the Model Ops agent's real `ToolClient` over HTTP.
- **GET with a nested object:** the registry declares `GET /tools/model_health` with a `model` object, and the agents' client sends it as a Python dict repr (`str(dict)`), not JSON. The API accepts JSON or a Python literal (`ast.literal_eval`, literals only). Cleaner fix: the agents client should send JSON, or the endpoint should be POST (contract change).
- **Comparison needs the same frames.** Observations are aligned by `(cam_id, frame_seq)`; a shadow model must run on the same grabbed frames as the live one. Tracks are paired by IoU 0.5; agreement definitions are in `comparison.py`. Cow identity is not used.
- **Watchdog rules are constants** in `health.py`: 3 crashes in a row, more than 60 tracks in a frame, a zero-area box, or a label the manifest does not declare. A tripped model is disabled at once and stays flagged `tripped` until a proposal re-enables it. Errors reach it through `record_model_error`; nothing calls that from the vision worker yet.
- **Drift score** is the gap between mean detection confidence in the second and first half of the window; it is a rough hint, not a statistical test. `cow_count_vs_rfid_ratio` needs `rfid_present` to be set by whoever reads `reader_event`.
- **Rollback** disables the live model and revives the most recently retired version of the same name. Disabling a live model leaves its signals unbound (a data gap) until another model is promoted.
- **Proposal ids are plain counters** and a proposal is only checked to be applicable when created and again when applied; it is not de-duplicated.
- No proposal is ever approved or applied automatically (Cut item "automatic promotion" stays out).
- Tests run with the agents module's virtualenv on this machine (`PYTHONPATH=src`) because `uv` is not installed here.
