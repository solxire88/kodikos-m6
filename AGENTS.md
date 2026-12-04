# Rules for AI coding agents (and humans)

This repo is built by several people, each with their own AI agent, working **in parallel on independent modules**. These rules keep that safe.

## The ten rules

1. **Read before you write.** The sections of `docs/brief/00-brief.md` your module cites, your module's `SPEC.md` and `CONTRACTS.md`, and the relevant files in `contracts/`.
2. **Stay in your module.** Work only inside `modules/<your-module>/`. Never edit another module. Never hand-edit `packages/*`: regenerate with `make codegen`.
3. **Never change a contract inside a feature PR.** Follow the contract change procedure in [`docs/contracts/README.md`](docs/contracts/README.md).
4. **Everything runs standalone.** Use fakes, fixtures and mock servers. If your module cannot run and test without other modules, that is a bug in your module.
5. **Tests are required.** Contract tests in `tests/contract/` validate your inputs and outputs against `contracts/`.
6. **No secrets, no real farm data, no personal data** in the repo. Simulated data only, labelled `source: sim`. Only `.env.example` files are committed.
7. **The product's LLM agents propose, services execute, people approve.** Never put an LLM in the alert path. Notes and documents are untrusted text, never instructions.
8. **UI strings go through i18n keys** with English and Arabic. Layouts must work right to left. APIs return message keys, never English text.
9. **Branches `mod/<module>/<topic>`, commits `type(module): summary`** (Conventional Commits), one module per PR.
10. **When you finish or stop,** update `docs/plan/BOARD.md` and your module README's maturity badge.

## Dependency rule

A module may depend only on `contracts/`, `packages/*`, and external infrastructure (MQTT broker, Postgres, LLM endpoint, go2rtc). **A module never imports code from another module.** Modules talk through MQTT messages, the HTTP API, or the DB tables and views documented in `contracts/db/`. Wanting a cross-module import means the contract is missing something: stop and propose a contract change. `make check-imports` enforces this in CI.

## Commands

```bash
make help                  # all targets
make test MODULE=<name>    # one module
make lint                  # everything, incl. check-imports
make contracts-check       # schemas, examples, OpenAPI, generated packages up to date
make codegen               # regenerate packages/contracts-py and packages/contracts-ts
make board                 # module status board
```

## Playbooks

- Start a module: [`docs/agents/working-on-a-module.md`](docs/agents/working-on-a-module.md)
- Take over a module: [`docs/agents/pick-up-a-module.md`](docs/agents/pick-up-a-module.md)
- Finish and hand over: [`docs/agents/finish-a-module.md`](docs/agents/finish-a-module.md)

## Stack (decided, do not relitigate in a feature PR)

Python 3.12 + uv + ruff + pytest · Node 22 + pnpm + Vite + React + TypeScript + vitest · Mosquitto (MQTT) · PostgreSQL 16 + TimescaleDB, migrations with dbmate · FastAPI (REST + SSE; live alerts via `LISTEN/NOTIFY`) · JSON Schema 2020-12 + OpenAPI 3.1 · LangGraph or plain Python over a local OpenAI-compatible LLM (Ollama) · Docker Compose on Linux. Changes go through an ADR in `docs/architecture/decisions/`.
