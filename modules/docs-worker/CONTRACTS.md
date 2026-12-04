# docs-worker — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| consumes | `cow_document`, `cow_note` (role `barn_docs_worker`) | v1 | tables |
| consumes | `NOTIFY document_pending` | v1 |  |
| produces | `doc_chunk`, `cow_document.extraction_status` | v1 | tables |
| produces | `system.health.v1` (`docs-worker`) | v1 | Should |
| consumes | `cow_document` rows with `category = 'reference'` and no cow | v1 | added 2026-12-05; same extraction as other documents |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
