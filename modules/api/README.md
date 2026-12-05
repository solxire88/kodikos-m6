# api

![maturity](https://img.shields.io/badge/maturity-in%20progress-yellow)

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
make -C modules/api run        # serves http://127.0.0.1:8000/api/v1 (docs at /api/v1/docs)
make test MODULE=api           # from the repo root; DB tests need TEST_DATABASE_URL
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.

## First login

There is no sign-up route. Create the first user from the command line (the password is
read from the environment, never from arguments or shell history):

```bash
export DATABASE_URL=postgres://... SITE_ID=site-dev BARN_NEW_USER_PASSWORD='at-least-10-chars'
uv run barn-api --create-user admin --role admin
```

Sessions are signed tokens (`SESSION_SECRET`), sent as `Authorization: Bearer` or the
`barn_session` HttpOnly cookie. They last `SESSION_TTL_HOURS` (default 12).

## Implemented routes (phases 1 and 2)

| Group | Routes |
| --- | --- |
| auth | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/me` |
| cows | `GET/POST /cows`, `GET /cows/{cow_id}`, `GET/POST /cows/{cow_id}/tags`, `GET /cows/{cow_id}/timeline` |
| records | `GET/POST /cows/{cow_id}/events`, `POST /imports/records` |
| notes | `GET/POST /cows/{cow_id}/notes`, `PATCH/DELETE /notes/{note_id}`, `GET /notes/{note_id}/revisions` |
| documents | `GET/POST /cows/{cow_id}/documents`, `GET/PATCH/DELETE /documents/{document_id}`, `GET /documents/{document_id}/content` |
| herd | `GET /herd/overview`, `GET /herd/attention` |
| detections | `GET /cameras/{cam_id}/detections/stream` (SSE; relays vision's `cow.observation.v1` from MQTT; needs `MQTT_HOST`) |
| alerts | `GET /alerts`, `GET /alerts/{alert_id}`, `POST /alerts/{alert_id}/acknowledge`, `POST /alerts/{alert_id}/feedback`, `GET /alerts/stream` (SSE) |
| system | `GET /system/status`, `GET /system/gaps` |

A new cow's `cow_id` is its `farm_number` (letters, digits, `-` and `_`, up to 32).

## CSV import formats

`POST /imports/records?kind=<kind>&dry_run=true` with a `text/csv` body (UTF-8, comma,
semicolon or tab separated, header row required, at most 5 MB). Dates are `YYYY-MM-DD` or
`DD/MM/YYYY`. Error rows are spreadsheet rows (the header is row 1).

| kind | Required columns | Optional columns |
| --- | --- | --- |
| `cows` | `farm_number`, `status` | `name`, `birth_date`, `breed`, `sex`, `group`, `dam_farm_number`, `sire`, `acquired_date`, `acquired_source` |
| `tags` | `farm_number`, `tag_id`, `tag_type` | `valid_from` (ISO timestamp, UTC if no offset) |
| `repro` | `farm_number`, `kind`, `event_date` | any other column is stored in `details` (e.g. `sire`, `result`) |
| `health` | `farm_number`, `kind`, `event_date` | any other column is stored in `details` |

The import is all or nothing: it is committed only when `dry_run=false` and every row passes.
A dry run does the same database work and rolls it back, so its report also shows duplicates
and tags already in use.
