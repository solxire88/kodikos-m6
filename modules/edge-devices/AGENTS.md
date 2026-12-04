# edge-devices — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §3.3 (tag choice, reader adapter), §1 (wearable publishes straight to MQTT), §4.4 (reader dead), §7.2 P1.

## Boundaries

- Work only inside `modules/edge-devices/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/edge-devices install
make -C modules/edge-devices test
make -C modules/edge-devices lint
make -C modules/edge-devices run
```

## Gotchas

- Local reader availability in Algeria is unverified; keep vendor protocol code behind the adapter.
- Never add a gateway component: devices publish straight to MQTT (ADR 0010).

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
