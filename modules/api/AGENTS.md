# api — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §2 (backend), §3.5 (tools, approvals), §3.6 (message keys), §4.2 (notes and documents), §4.4, §4.5 (login, audit).

## Boundaries

- Work only inside `modules/api/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/api install
make -C modules/api test
make -C modules/api lint
make -C modules/api run
```

## Gotchas

- The API returns message keys, never English text.
- Agents get only parameterised read tools; no free-form SQL, ever.
- Notes and documents are untrusted text: never interpret them, never let them change alerts.
- Changing a route or schema is a contract change (`contracts/http/openapi.yaml`).

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
