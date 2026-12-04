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

- [ ] A model is registered only if its manifest validates against `model-manifest.schema.json`.
- [ ] Watchdog disables a crashing or nonsensical model immediately, without waiting for an agent.
- [ ] Approved proposals (and only approved ones) are applied; every change is audited.
- [ ] `compare_models` returns per-signal agreement between two versions over a window.
- [ ] Tool API responses validate against `tools.schema.json` result schemas.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Registry: register manifest, state machine (registered → shadow → canary → live → disabled/retired)
- [ ] (Must) Signal binding: one authoritative model per signal; deterministic fusion
- [ ] (Must) Schedule which model runs on which camera/zone at what fps, within a CPU budget
- [ ] (Must) Health and drift counters; cow count vs RFID presence check
- [ ] (Must) Watchdog: disable on crash or implausible output
- [ ] (Must) Tool API (HTTP) for Model Ops: list_models, model_health, compare_models, run_replay_check, create_proposal
- [ ] (Must) Apply approved proposals (`LISTEN proposal_changed`)
- [ ] (Should) Shadow comparison report across two mock model versions (demo)
- [ ] (Should) Replay check against stored clips for model onboarding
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

- Skeleton only: no business logic yet.
