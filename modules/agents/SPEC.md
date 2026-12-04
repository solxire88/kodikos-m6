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

- [ ] With a fake LLM and stubbed tools, golden evals pass in English and Arabic.
- [ ] Post-check rejects any number or cow ID absent from the run's tool output; the run falls back to a template.
- [ ] Every run and tool call is logged in `agent_run` with source IDs.
- [ ] Tool calls validate against `tools.schema.json` (agent allowlists enforced client-side too).
- [ ] If the LLM is down, briefings use templates and nothing else changes.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) LLM client over an OpenAI-compatible endpoint (env-configured) with a fake for tests
- [ ] (Must) Tool client generated from `tools.schema.json`; reject calls outside the allowlist
- [ ] (Must) Post-check: numbers and cow IDs must appear in tool output; citations required for record claims
- [ ] (Must) Herd Insights: alert explanation citing events, notes and documents
- [ ] (Must) Template fallbacks (message keys) for explanation and briefing
- [ ] (Should) Supervisor routing in the user's language
- [ ] (Should) Herd Insights: morning briefing; questions answered via `herd_stats`
- [ ] (Should) Model Ops: comparison report across two mock versions and a promotion proposal
- [ ] (Should) Golden-file evals in `tests/evals/` (EN + AR), including prompt-injection notes from `barn_testkit.notes`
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
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
