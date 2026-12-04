# web

![maturity](https://img.shields.io/badge/maturity-in%20progress-yellow)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

React PWA for staff: overview and attention list, cow page (record, notes, documents, signals, alerts), live view, system status and approval queue, in English and Arabic (RTL) from the first screen.

| | |
| --- | --- |
| Brief | §2 (frontend), §3.6 (English and Arabic), §4.2 (cow page), §4.4 (what staff see), §5 (MVP list and demo script) |
| Wave | 1 |
| Owns | `modules/web/` |
| Consumes | HTTP contract only (`@barn/contracts` types, `openapi.yaml` mock server); go2rtc (MSE over WebSocket, JPEG snapshot fallback) for live view, through the `/live` proxy path |
| Produces | the UI |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
pnpm install                      # repo root, once
pnpm --filter web mock            # Prism mock API from contracts/http/openapi.yaml on :4010
pnpm --filter web dev             # Vite dev server, proxies /api to the mock
make test MODULE=web
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
