# agents — spec

Traces to `docs/brief/00-brief.md`: §3.5 (multi-agent layer, safety rules, runtime, scope), §3.6 (generated text is templated), §4.2 (how agents use notes and documents).

## Purpose

Agent layer: Supervisor, Model Ops, Herd Insights and Records on LangGraph (or plain Python) over a local OpenAI-compatible LLM; bilingual templates; a post-check that rejects numbers or cow IDs not in tool output; template fallbacks.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | Agent alert explanations that cite the cow's events, notes and documents |
| Should | Agent layer: Supervisor, Herd Insights (briefing, alert explanation) and a Model Ops comparison report with approval queue |
| Cut 1 | Records agent (typed notes and uploaded documents to draft events) |
| Cut 2 | Free-form chat; keep briefings, alert explanations and the model comparison report |

## Acceptance criteria

- [x] With a fake LLM and stubbed tools, golden evals pass in English and Arabic.
- [x] Post-check rejects any number or cow ID absent from the run's tool output; the run falls back to a template.
- [x] Every run and tool call is logged in `agent_run` with source IDs.
- [x] Tool calls validate against `tools.schema.json` (agent allowlists enforced client-side too).
- [x] If the LLM is down, briefings use templates and nothing else changes.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) LLM client over an OpenAI-compatible endpoint (env-configured) with a fake for tests
- [x] (Must) Tool client generated from `tools.schema.json`; reject calls outside the allowlist
- [x] (Must) Post-check: numbers and cow IDs must appear in tool output; citations required for record claims
- [x] (Must) Herd Insights: alert explanation citing events, notes and documents
- [x] (Must) Template fallbacks (message keys) for explanation and briefing
- [x] (Should) Supervisor routing in the user's language (LangGraph graph in `supervisor.py`)
- [ ] (Should) Herd Insights: morning briefing; questions answered via `herd_stats`
- [x] (Should) Model Ops: comparison report across two mock versions and a promotion proposal
- [x] (Should) Golden-file evals in `tests/evals/` (EN + AR), including prompt-injection notes from `barn_testkit.notes`
- [ ] (Cut) Records agent (cut-first item 1)
- [ ] (Cut) Free-form chat (cut-first item 2)

## Standalone dev mode

Everything runs with a **fake LLM** (scripted responses) and **stubbed tools** (`httpx.MockTransport` returning `tools.schema.json`-shaped results). No API, orchestrator or Ollama needed. Optional: `docker compose --profile ollama up` for a real local model.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=agents` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=agents` and `make lint` green
- [x] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [x] README (maturity badge) and this SPEC (task checklist) updated
- [x] Fixtures committed under `fixtures/`
- [x] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [x] Known gaps listed below

### Known gaps

- **Supervisor is a LangGraph graph with in-memory state.** `supervisor.py` routes one request (`understand` → herd_explain | herd_briefing | model_ops | ask_alert_id | refuse) and calls the specialist's existing entry point; it reads no data. Route order: caller's `task` (no LLM), LLM label from a fixed list, EN + AR keywords, else `unsupported`. The alert ID comes from the caller or a strict pattern, never from the LLM. `build_graph(team, checkpointer=...)` accepts any LangGraph checkpointer, but nothing wires `langgraph-checkpoint-postgres` yet, and there is no interrupt step: approval stays in the API's `/proposals`. The Supervisor logs its own `agent_run` (agent `supervisor`) with the child run IDs in `output`; it does not set `parent_id` (the run log has no such field). Never run against a real LLM: the router prompt is untested on a 7-8B model, in English or Arabic. CLI: `barn-agents ask "why was alert 77 raised?"`.
- **Not built yet:** `herd_stats` questions (`answer_question`), Records (`draft_events`, Cut), multi-step requests (one request runs one specialist).
- **Model Ops is rule-based, no LLM.** `model_ops.compare_and_propose` reads `list_models`, `compare_models` (last 24 h), `model_health` and `run_replay_check`, then opens at most one proposal with `create_proposal`. Rules, first match wins: failed replay or tripped candidate watchdog → `disable` the candidate; every signal agrees at 0.90 or more, candidate error rate at most 2 %, health and replay present → `promote` (rationale says so when the live model's watchdog tripped); anything else → report only. Missing data never promotes. Report and rationale are message keys (`agent.model_ops.*`), so no number can be invented. Thresholds are constants in `model_ops.py`, not config.
- **Model Ops never run against the real orchestrator.** `/tools/*` is not built (orchestrator not started). The CLI reads `ORCHESTRATOR_BASE_URL` (default `http://localhost:8001`, a guess to confirm) and `AGENT_TOKEN_MODEL_OPS`. Nothing stops two runs from opening the same proposal twice: de-duplication belongs to whoever stores proposals. Rollback, enable_shadow and schedule actions are not proposed yet.
- **Briefing is a template only.** `make_briefing` writes message keys from `attention_list` (row in `briefing`, `generated_by='template'`). The LLM-narrated briefing is still to do.
- **Never run against the real API or a real LLM.** The `/agent-tools/*` endpoints are not in the API yet (API owner). The per-agent token is read from `AGENT_TOKEN_HERD_INSIGHTS` and sent as `X-Agent-Token`; confirm the name with the API owner. Try Ollama (`LLM_MODEL`, a 7-8B instruct model) before trusting the prompt.
- **Fixed tool plan, no LLM tool loop.** Herd Insights always reads `alert_evidence`, `cow_summary`, `cow_notes` and `search_cow_documents` (queries per alert type, EN and AR) and the LLM only narrates. Calls still go through the schema and allowlist checks.
- **The post-check checks figures, not wording.** It rejects numbers, dates, IDs and citation markers that are not in tool output, and a sentence with a figure and no `[S<n>]`. It cannot tell that a sentence gives treatment advice: safety there rests on the prompt, read-only tools and no write path. A model that rounds a number is rejected and the template is used.
- **Run on demand only.** `barn-agents explain|briefing` is a CLI. Nothing triggers it on a new alert, and the API and web do not read `agent_run` output yet. The compose `agents` profile starts the CLI, which prints help and exits.
- **Message keys live here.** `src/barn_agents/messages/{en,ar}.json` (50 keys, `agent.*`) must be merged into the web catalog by the web owner. Reason keys inside `attention_list` belong to the API and web catalogs; the CLI prints them raw. The Arabic needs a native speaker's review.
- **One INSERT per run.** `barn_agent_ro` has no SELECT on `agent_run`, so `UPDATE ... WHERE id` is refused; a crash mid-run leaves no row.
- **Windows dev:** `pip install uv` then `python -m uv ...`. DB tests need `TEST_DATABASE_URL`.
