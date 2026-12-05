# api — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| implements | `contracts/http/openapi.yaml` | 0.1.0 | all resource groups |
| implements | `contracts/agent-tools/tools.schema.json` (provider `api`) | v1 | allowlists |
| consumes | orchestrator tool API (`tools.schema.json`, provider `orchestrator`) | v1 | HTTP |
| consumes | DB tables and `agent_v_*` views (`barn_api`, `barn_agent_ro` roles) | v1 |  |
| consumes | `NOTIFY alert_changed` | v1 | → SSE |
| consumes | MQTT `barn/{site}/cam/{cam_id}/obs/v1` (`cow.observation.v1`) | v1 | → `GET /cameras/{cam_id}/detections/stream` SSE; added 2026-12-05 |
| implements | `/reference-documents`, `/agent-tools/search_reference_documents` (reference library) | 0.1.0 | added 2026-12-05; reads `agent_v_reference_chunk` |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
