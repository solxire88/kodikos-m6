# api — spec

Traces to `docs/brief/00-brief.md`: §2 (backend), §3.5 (tools, approvals), §3.6 (message keys), §4.2 (notes and documents), §4.4, §4.5 (login, audit).

## Purpose

FastAPI backend: auth, herd and attention list, cows and records, notes, documents (storage and serving), alerts and feedback, time series, system status, orchestrator proxy, agent tool endpoints and the SSE alert stream.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | Herd overview with a ranked **attention list** (top cows, severity, reason) |
| Must | Cow page: record summary, notes, documents, 7-day signals with personal baseline band, alert history, clips |
| Must | Alert evidence + event clip + acknowledge / false-alarm / vet-called buttons |
| Must | Records import from CSV (cows, tags, insemination, calving, treatments) |
| Must | System status page and data-gap banners (camera, reader, wearable, model, disk) |
| Must | Login, audit log and a bilingual interface (English and Arabic, right to left) |
| Must | Per-cow notes and document upload (PDF, photo) on one timeline with alerts |
| Should | Model and rule page with version, shadow comparison, false-alarm rate |

## Acceptance criteria

- [ ] `/api/v1/health` responds without auth; every other route requires a session.
- [ ] Responses validate against `openapi.yaml` (schemathesis or model round-trip tests).
- [ ] No English strings in responses: only `LocalizedMessage` keys.
- [ ] SSE stream delivers an alert within 2 s of `NOTIFY alert_changed`.
- [ ] Documents are stored content-addressed (SHA-256), served only through authenticated routes, max 25 MB, allowed types only.
- [ ] Agent tool routes enforce the per-agent allowlist from `tools.schema.json`.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) App skeleton, settings from env, `/health`, OpenAPI served from the contract
- [ ] (Must) Auth: login/logout/me, password hashing, session token, audit log
- [ ] (Must) Herd overview and attention list (reads detection's ranking; never re-ranks)
- [ ] (Must) Cows, tags, timeline, record events (append-only, corrections), suppressions
- [ ] (Must) CSV import with dry-run report
- [ ] (Must) Notes with revisions and soft delete; documents upload/download/metadata
- [ ] (Must) Alerts: list, detail with evidence, acknowledge, feedback; SSE via `LISTEN alert_changed`
- [ ] (Must) Time series with baseline band and coverage; system status and data gaps
- [ ] (Must) Agent tool endpoints (read-only + `create_draft_event`) with allowlist and logging
- [ ] (Should) Orchestrator proxy and approval queue (approve/reject proposals)
- [ ] (Should) Briefings endpoints; alert explanation with template fallback
- [ ] (Should) Clips metadata and download
- [ ] (Cut) Roles beyond staff/admin
- [ ] (Cut) ClamAV scan on upload (pilot)

## Standalone dev mode

`uv run barn-api` serves `/api/v1/health` with no DB. Tests use FastAPI `TestClient`; DB tests use `migrated_database`; the orchestrator is a stub (`httpx.MockTransport`). The `web` module never needs this module: it uses a mock server generated from `openapi.yaml`.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=api` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=api` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
