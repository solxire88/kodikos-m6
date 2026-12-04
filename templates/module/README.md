# __NAME__

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity badge values: `skeleton` → `in progress` → `ready for integration` → `done`. Update it with `docs/plan/BOARD.md`.

**Purpose:** TODO one sentence (brief section X).

| | |
| --- | --- |
| Owns | TODO |
| Consumes | TODO (see `CONTRACTS.md`) |
| Produces | TODO (see `CONTRACTS.md`) |
| Wave | TODO |

## Run standalone

```bash
make -C modules/__NAME__ install   # uv sync
make -C modules/__NAME__ run       # starts, logs version
make test MODULE=__NAME__          # from repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
