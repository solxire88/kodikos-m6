# simulator — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §3.2 (simulated data), §3.3 (identity sources), §4.4 (failures to inject), §5 demo script, §7.1 M1/M6.

## Boundaries

- Work only inside `modules/simulator/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/simulator install
make -C modules/simulator test
make -C modules/simulator lint
make -C modules/simulator run
```

## Gotchas

- Simulated data must be impossible to mistake for real: `source: sim` on every message.
- Do not write to the database. Records reach the DB through the API CSV import or `modules/db/seed`.
- Ground truth goes only to `sim/truth`; never put latent state into observation messages.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
