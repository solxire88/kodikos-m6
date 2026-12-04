---
description: Run the handoff checklist for a module (follows docs/agents/finish-a-module.md)
argument-hint: <module> [status]
---

Hand over module from `$ARGUMENTS` (first word = module; optional second = target status, default `ready for integration`), following `docs/agents/finish-a-module.md`.

1. Run `make test MODULE=<module>` and `make -C modules/<module> lint`; report output. Stop if red.
2. Run `make check-imports`; confirm no cross-module imports.
3. `git diff --stat origin/main...HEAD`: confirm only `modules/<module>/` (and `docs/plan/BOARD.md`) changed. If `contracts/` or `packages/` changed, stop: that needs a separate contract-change PR.
4. Update `modules/<module>/SPEC.md`: tick finished tasks, write honest **Known gaps**.
5. Update the maturity badge in `modules/<module>/README.md` and the module's row in `docs/plan/BOARD.md` (status, branch/PR, today's date, notes).
6. Check fixtures are committed and contain only simulated data, no secrets.
7. Draft the PR description from `.github/PULL_REQUEST_TEMPLATE.md`. Do not push or open the PR unless I ask.
