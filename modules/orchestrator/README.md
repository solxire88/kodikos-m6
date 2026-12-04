# orchestrator

![maturity](https://img.shields.io/badge/maturity-in%20progress-yellow)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Deterministic model orchestrator: model registry and manifests, scheduling within the compute budget, shadow and canary comparison, health and drift counters, watchdog, tool API for Model Ops, and applying approved proposals.

| | |
| --- | --- |
| Brief | §3.1 (versioning, rollout, several models), §3.5 (model orchestrator, Model Ops tools, safety rules), §4.4 (bad predictions) |
| Wave | 1 |
| Owns | `modules/orchestrator/`, private `orch_*` tables |
| Consumes | DB (`track_obs`, `reader_event`, `clip`, config views, `agent_proposal`), MQTT (health) |
| Produces | `model_registry`, `signal_binding`, `model_schedule`; tool API (`list_models`, `model_health`, `compare_models`, `run_replay_check`, `create_proposal`) |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/orchestrator install    # uv sync
uv run barn-orchestrator demo     # shadow comparison, proposal, approval, apply (simulated models)
AGENT_TOKEN_MODEL_OPS=dev-token uv run barn-orchestrator serve   # tool API on :8100 (TOOL_API_PORT); with DATABASE_URL, proposals go through agent_proposal
make test MODULE=orchestrator           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
