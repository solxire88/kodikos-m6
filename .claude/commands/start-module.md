---
description: Claim and start work on a module (follows docs/agents/working-on-a-module.md)
argument-hint: <module>
---

Start work on module `$ARGUMENTS`, following `docs/agents/working-on-a-module.md` and `docs/agents/pick-up-a-module.md`.

1. Read `AGENTS.md`, `modules/$ARGUMENTS/README.md`, `SPEC.md`, `CONTRACTS.md`, `AGENTS.md`, and the brief sections that `SPEC.md` cites in `docs/brief/00-brief.md`.
2. Read the contracts listed in `CONTRACTS.md`.
3. Check `docs/plan/BOARD.md`: if the module is `in progress` under someone else, stop and tell me. Otherwise propose the board update (owner, `in progress`, branch `mod/$ARGUMENTS/<topic>`, today's date).
4. If not already in a dedicated worktree, show me the `git worktree add ../barn-$ARGUMENTS -b mod/$ARGUMENTS/<topic> origin/main` command instead of switching branches here.
5. Run `make test MODULE=$ARGUMENTS` and report the result.
6. Summarise: current maturity, ticked vs open Must tasks, known gaps, and the next three Must tasks you would do. Do not change code until I confirm.

Rules: stay inside `modules/$ARGUMENTS/`; never edit `contracts/` or `packages/` in this work (contract changes follow `docs/contracts/README.md`).
