# db — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §4.1 (data model), §4.2 (notes and documents), §4.3 (time series), §3.5 safety rules (scoped roles).

## Boundaries

- Work only inside `modules/db/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/db migrate
make -C modules/db rollback
make -C modules/db new NAME=<name>
make test MODULE=db
```

## Gotchas

- Migrations are contract changes when they touch a table or view listed in `contracts/db/`: follow the contract change procedure.
- Unique keys on hypertables must include the time column `ts`.
- Roles are cluster-wide: migrations create them `NOLOGIN` and never drop them in `down`.
- dbmate wraps each migration in a transaction; do not add statements that cannot run in one.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
