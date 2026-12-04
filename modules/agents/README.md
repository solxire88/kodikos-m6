# agents

![maturity](https://img.shields.io/badge/maturity-in%20progress-yellow)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Agent layer: Supervisor, Model Ops, Herd Insights and Records on LangGraph (or plain Python) over a local OpenAI-compatible LLM; bilingual templates; a post-check that rejects numbers or cow IDs not in tool output; template fallbacks.

| | |
| --- | --- |
| Brief | §3.5 (multi-agent layer, safety rules, runtime, scope), §3.6 (generated text is templated), §4.2 (how agents use notes and documents) |
| Wave | 2 |
| Owns | `modules/agents/`, prompts, golden evals in `tests/evals/` |
| Consumes | API agent-tool endpoints, orchestrator tool API, LLM endpoint (`LLM_BASE_URL`) |
| Produces | `agent_run`, `agent_citation`, `briefing`; proposals and drafts via tool calls only |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/agents install    # uv sync
uv run barn-agents explain --scenario lameness_4127 --no-llm --locale ar   # stub tools, template text
uv run barn-agents explain --alert-id 77 --locale en                       # real API + LLM (env below)
uv run barn-agents briefing --scenario lameness_4127 --no-llm
uv run barn-agents model-ops --scenario model_ops_cow_counter --locale ar  # compare two mock versions
make test MODULE=agents           # from the repo root
```

Environment: `API_BASE_URL`, `AGENT_TOKEN_HERD_INSIGHTS`, `ORCHESTRATOR_BASE_URL`, `AGENT_TOKEN_MODEL_OPS` (model-ops), `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, and `DATABASE_URL` + `SITE_ID` to log runs as role `barn_agent_ro` (without `DATABASE_URL` runs are only printed).

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
