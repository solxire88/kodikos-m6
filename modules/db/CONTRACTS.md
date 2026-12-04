# db — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| implements | `contracts/db/README.md` tables and roles | v1 |  |
| implements | `contracts/db/views.md` views | v1 |  |
| implements | NOTIFY `alert_changed`, `proposal_changed`, `document_pending` | v1 | triggers |

Contract tests: `tests/` check every migration has up and down sections and (with `TEST_DATABASE_URL`) that up → down → up works and every table/view in `contracts/db/` exists.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
