# orchestrator — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §3.1 (versioning, rollout, several models), §3.5 (model orchestrator, Model Ops tools, safety rules), §4.4 (bad predictions).

## Boundaries

- Work only inside `modules/orchestrator/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/orchestrator install
make -C modules/orchestrator test
make -C modules/orchestrator lint
make -C modules/orchestrator run
```

## Gotchas

- This is ordinary deterministic code, not an LLM.
- Agents can only create proposals here; only a person approves, only this service applies.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
