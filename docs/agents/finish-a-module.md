# Finishing (or pausing) a module

## Handoff checklist

- [ ] `make test MODULE=<module>` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure
- [ ] `README.md` maturity badge updated (`in progress` / `ready for integration` / `done`)
- [ ] `SPEC.md` task checklist ticked; **Known gaps** listed honestly
- [ ] Fixtures committed under `fixtures/` (simulated data only)
- [ ] `docs/plan/BOARD.md` row: status, branch/PR, last updated, notes
- [ ] PR uses the template; screenshots in both directions for UI

## Statuses

| Status | Meaning |
| --- | --- |
| `not started` | skeleton only |
| `in progress` | someone owns it and is working |
| `ready for integration` | all Must tasks done, standalone tests green, waiting to be wired end to end |
| `done` | integrated end to end through the simulator and demo-tested |

## Pausing without finishing

Set status `in progress`, owner blank or "paused", and write in **notes** what is half-done and the next task. Push the branch. The next person follows [`pick-up-a-module.md`](pick-up-a-module.md).
