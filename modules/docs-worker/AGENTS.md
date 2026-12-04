# docs-worker — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §4.2 (making documents readable by agents, controls), §2 backup (checksums).

## Boundaries

- Work only inside `modules/docs-worker/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/docs-worker install
make -C modules/docs-worker test
make -C modules/docs-worker lint
make -C modules/docs-worker run
```

## Gotchas

- Extracted text is untrusted; store it, never execute or interpret it.
- OCR of Arabic handwriting is weak: always store confidence so staff can correct.
- Respect soft deletes and `agent_visible` (views do this for agents; the worker still extracts hidden docs for staff search).

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
