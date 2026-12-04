# Working on this repo as a team

One person (and their AI agent) owns one module at a time. Modules meet only through `contracts/`. Rules: [`AGENTS.md`](AGENTS.md). Status: [`docs/plan/BOARD.md`](docs/plan/BOARD.md).

## Lead: one-time setup

| Step | How |
| --- | --- |
| Invite teammates | GitHub → Settings → Collaborators, or `gh api -X PUT repos/<owner>/<repo>/collaborators/<user> -f permission=push` |
| Assign owners | Replace `@TODO-*` in `.github/CODEOWNERS` and the owner column in `docs/plan/BOARD.md` |
| Protect `main` | Settings → Branches → rule for `main`: require a PR, 1 approval, review from Code Owners, status checks `changes` + `contracts-check`, no direct pushes |
| Label | Create `contract-change` (used by the contract change procedure) |
| Merge the scaffold | Review and merge PR #1 so everyone starts from the same `main` |

## Teammate: first hour

```bash
# tools: git, Docker, uv (https://docs.astral.sh/uv/), Node 22 + pnpm (corepack enable), Claude Code
git clone https://github.com/<owner>/kodikos-m6.git && cd kodikos-m6
cp .env.example .env            # set local passwords (never commit .env)
make install                    # uv envs + pnpm workspace
make up                         # Mosquitto + TimescaleDB + migrations (optional for most modules)
make test-all                   # everything green before you start
uvx pre-commit install          # optional: local hooks (ruff, prettier, gitleaks, codegen check)
```

## Claim a module and work

```bash
# 1. claim: set owner + "in progress" on your row in docs/plan/BOARD.md (small PR or ask the lead)
# 2. own worktree per module, so several agents never share a checkout
git fetch origin
git worktree add ../barn-<module> -b mod/<module>/<topic> origin/main
cd ../barn-<module>
# 3. start your agent there
claude                          # then: /start-module <module>
make test MODULE=<module>       # run often
```

- Work only in `modules/<module>/`. Commits: `feat(<module>): ...`.
- Push early, open a **draft PR** against `main`. CI runs only your module's job (plus `contracts-check`).
- When done: `/finish-module <module>` in Claude Code (or [`docs/agents/finish-a-module.md`](docs/agents/finish-a-module.md)), mark the PR ready, get a review, merge.
- Keep up to date: `git fetch origin && git rebase origin/main`.

## Need something from another module?

You never import its code. Either it is already in `contracts/` (use the generated `barn_contracts` / `@barn/contracts`), or you open a `contract-change` issue and PR following [`docs/contracts/README.md`](docs/contracts/README.md). Until it merges, keep working against a fake.

## Who works on what (suggested for 4–6 people)

| Person | Modules | Wave |
| --- | --- | --- |
| Lead | contracts review, `db`, `infra`, integration board | 0 |
| Data | `simulator`, then `ingest` | 1 |
| Rules | `detection` | 1 |
| Backend | `api`, then `orchestrator` | 1 |
| Frontend | `web` (EN + AR RTL) | 1 |
| Vision / ML | `vision`, then `agents` | 1 → 2 |
| (6th person) | `docs-worker`, `edge-devices` | 1 → 2 |

## Daily rhythm

- Start: `git fetch`, read the board, rebase your branch.
- Stop: push, update your SPEC checklist and board row (status, PR link, date, notes).
- Integration: once two connected modules are `ready for integration`, run them together through the simulator and tick the checks at the bottom of the board.
