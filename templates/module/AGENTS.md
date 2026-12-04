# __NAME__ — rules for AI agents

Read first: root `AGENTS.md`, this module's `SPEC.md` and `CONTRACTS.md`, and the brief sections cited in `SPEC.md`.

## Boundaries

- Work only inside `modules/__NAME__/`.
- Do not touch: other `modules/*`, `contracts/`, `packages/*` (generated or shared), root config.
- Talk to other modules only through MQTT, the HTTP API, or the DB tables/views listed in `CONTRACTS.md`.

## Commands

```bash
make -C modules/__NAME__ install
make -C modules/__NAME__ test
make -C modules/__NAME__ lint
make -C modules/__NAME__ run
```

## Gotchas

- TODO
