# Working on a module

For a person or AI agent starting work on a module that is `not started`.

## 1. Claim it

1. Open [`docs/plan/BOARD.md`](../plan/BOARD.md). Pick a module whose wave has started.
2. Set **owner** (your handle), **status** `in progress`, **branch**, **last updated** (YYYY-MM-DD). Commit that one-line change to `main` via a tiny PR (or ask the lead), so nobody else claims it.

## 2. Make a worktree (one per module)

Agents working at the same time must not share a checkout.

```bash
git fetch origin
git worktree add ../barn-<module> -b mod/<module>/<topic> origin/main
cd ../barn-<module>
```

Remove it when merged: `git worktree remove ../barn-<module>`.

## 3. Read

1. Root [`AGENTS.md`](../../AGENTS.md).
2. `modules/<module>/SPEC.md` (requirements, task checklist, standalone mode) and `CONTRACTS.md`.
3. The brief sections `SPEC.md` cites, in [`docs/brief/00-brief.md`](../brief/00-brief.md).
4. The contracts you consume and produce in `contracts/`.

## 4. Run it

```bash
make -C modules/<module> install
make test MODULE=<module>
make -C modules/<module> run
```

All green on a fresh skeleton. If not, fix that first.

## 5. Work

- Take tasks from the SPEC checklist top-down: Musts first.
- Stay in `modules/<module>/`. Commits: `feat(<module>): ...`, `test(<module>): ...`.
- Need a contract change? Stop and follow [`docs/contracts/README.md`](../contracts/README.md).
- Tick tasks in `SPEC.md` as you go; push often; open a draft PR early.

When done or stopping: [`finish-a-module.md`](finish-a-module.md).
