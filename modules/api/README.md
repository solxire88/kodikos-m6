# api

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

FastAPI backend: auth, herd and attention list, cows and records, notes, documents (storage and serving), alerts and feedback, time series, system status, orchestrator proxy, agent tool endpoints and the SSE alert stream.

| | |
| --- | --- |
| Brief | §2 (backend), §3.5 (tools, approvals), §3.6 (message keys), §4.2 (notes and documents), §4.4, §4.5 (login, audit) |
| Wave | 1 |
| Owns | `modules/api/`, the document store on disk |
| Consumes | DB tables and views; orchestrator tool API (HTTP) |
| Produces | `contracts/http/openapi.yaml`; `agent_proposal` (record drafts, approvals); app tables |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/api install    # uv sync
make -C modules/api run        # starts, logs version, exits (skeleton)
make test MODULE=api           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
