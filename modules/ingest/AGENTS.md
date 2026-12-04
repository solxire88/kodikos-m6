# ingest — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §3.3 (binding rule), §4.1 ingest rules, §4.3 (missing is not zero, clocks), §4.4 (reader dead, power cut).

## Boundaries

- Work only inside `modules/ingest/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/ingest install
make -C modules/ingest test
make -C modules/ingest lint
make -C modules/ingest run
```

## Gotchas

- MQTT redelivers (QoS 1): every write must be idempotent.
- Never write zeros for missing data; a gap is no row plus a `data_gap` marker.
- `sim_truth` is written here but detection must never read it.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
