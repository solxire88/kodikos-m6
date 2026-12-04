# detection — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §3.4 (version 0 detection), §4.3 (coverage), §4.4 (outage must not look like a sick cow), §5.

## Boundaries

- Work only inside `modules/detection/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/detection install
make -C modules/detection test
make -C modules/detection lint
make -C modules/detection run
```

## Gotchas

- Never put an LLM, a note or an agent in this path.
- Missing is not zero: a minute with no observation is no row or low coverage.
- Rules tuned on the simulator prove the pipeline, not clinical accuracy. Do not claim accuracy.
- Alert text is a message key + params (`alert.heat.title`), never English.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
