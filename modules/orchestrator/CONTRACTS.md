# orchestrator — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| implements | `tools.schema.json` provider `orchestrator` | v1 | tool API |
| consumes | `model-manifest.schema.json` | v1 |  |
| produces | `model_registry`, `signal_binding`, `model_schedule`; `agent_proposal` (model actions) | v1 | tables |
| consumes | `agent_proposal` status changes (`NOTIFY proposal_changed`) | v1 |  |
| produces | `system.health.v1` (`orchestrator`) | v1 | Should |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
