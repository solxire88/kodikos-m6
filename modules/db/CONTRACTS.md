# db — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| implements | `contracts/db/README.md` tables and roles | v1 |  |
| implements | `contracts/db/views.md` views | v1 |  |
| implements | NOTIFY `alert_changed`, `proposal_changed`, `document_pending` | v1 | triggers |
| consumes | `contracts/examples/valid/model-manifest__mock.json` | v1 | source of the seeded mock model |
| consumes | `barn_testkit.herd.sample_herd(40, seed=42)` | — | source of the seeded herd; shared with the simulator |

Implementation note: roles that insert or update by id (`barn_agent_ro` on `agent_run`, `agent_citation`, `briefing`; `barn_vision` on `clip`) have `SELECT` on the `id` column only, which Postgres requires for `RETURNING id` and `WHERE id = ...`. They still cannot read row contents.
| owns | migration `20261205000000_reference_documents` (`cow_document.cow_id` nullable for `reference`, view `agent_v_reference_chunk`) | v1 | added 2026-12-05 |

Contract tests: `tests/` check every migration has up and down sections and (with `TEST_DATABASE_URL`) that up → down → up works, every table/view in `contracts/db/` exists, every role can do exactly what the Roles table says (`test_roles.py`), and every NOTIFY channel fires (`test_notify.py`).

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
