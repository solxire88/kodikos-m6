# web — rules for AI agents

Read first: root [`AGENTS.md`](../../AGENTS.md), this module's [`SPEC.md`](SPEC.md) and [`CONTRACTS.md`](CONTRACTS.md), and the brief sections: §2 (frontend), §3.6 (English and Arabic), §4.2 (cow page), §4.4 (what staff see), §5 (MVP list and demo script).

## Boundaries

- Work only inside `modules/web/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*`, root config files. Need a change there? Stop and follow `docs/contracts/README.md` (contracts) or ask the owner.
- Talk to other modules only through the contracts listed in `CONTRACTS.md`. Never import another module's code.
- Simulated data only in fixtures (`source: sim`); no secrets, no real farm or personal data.

## Commands

```bash
pnpm --filter web mock
pnpm --filter web dev
pnpm --filter web test
pnpm --filter web lint
pnpm --filter web build
```

## Gotchas

- Use `margin-inline-start` etc., never `left`/`right`.
- Arabic has six plural forms: always use ICU plural syntax.
- Western digits by default, Africa/Algiers time zone, Gregorian calendar (confirm with farm staff).
- Do not fetch fonts or scripts from a CDN; the barn may be offline.

## When you stop

Update the task checklist in `SPEC.md`, the maturity badge in `README.md`, and this module's row in `docs/plan/BOARD.md`.
