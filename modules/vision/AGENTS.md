# vision — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §3.1 (CV model plug-in), §2 (go2rtc, clip recorder, ONNX Runtime), §4.4 (camera dead, bad predictions), §7.1 M3.

## Boundaries

- Work only inside `modules/vision/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
make -C modules/vision install
make -C modules/vision test
make -C modules/vision lint
make -C modules/vision run
```

## Gotchas

- Check licences: Ultralytics YOLO is AGPL-3.0; prefer Apache-2.0 models.
- Models are stateless; tracking belongs to the worker.
- Only emit signals listed in the model manifest's `capabilities`.
- Never send video or frames to agents or the API.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
