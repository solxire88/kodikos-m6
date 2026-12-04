# agents

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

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
make -C modules/agents run        # starts, logs version, exits (skeleton)
make test MODULE=agents           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
