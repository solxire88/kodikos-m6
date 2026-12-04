# Picking up a module

For a new person or agent starting a `not started` module, or taking over an `in progress` one.

## Not started

Follow [`working-on-a-module.md`](working-on-a-module.md) from step 1.

## Taking over in progress work

1. **Board:** read the row in [`docs/plan/BOARD.md`](../plan/BOARD.md): owner, branch/PR, notes. Tell the previous owner; update owner to you.
2. **Branch:** `git fetch origin && git worktree add ../barn-<module> <branch>`.
3. **Read, in order:**
   - `modules/<module>/README.md` (maturity) and `SPEC.md` (ticked tasks, **Known gaps**)
   - `git log --oneline origin/main..<branch> -- modules/<module>` and the open PR discussion
   - `CONTRACTS.md` and the contracts it lists
4. **Verify:** `make test MODULE=<module>`. If red, fixing it is your first task; note it on the board.
5. **Continue** from the first unticked Must task.

## For AI agents

Prompt to start a session (or use `/start-module <module>` in Claude Code):

> Read AGENTS.md, then modules/<module>/README.md, SPEC.md, CONTRACTS.md and the brief sections SPEC.md cites. Run `make test MODULE=<module>`. Summarise state and the next three unticked Must tasks before changing anything.
