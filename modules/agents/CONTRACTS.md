# agents — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| consumes | `tools.schema.json` (all providers) | v1 | allowlists per agent |
| consumes | API `/agent-tools/*` and orchestrator `/tools/*` | 0.1.0 | HTTP |
| produces | `agent_run`, `agent_citation`, `briefing` (role `barn_agent_ro`) | v1 | tables |
| consumes | tool `search_reference_documents` (agent `herd_insights`) | v1 | added 2026-12-05; text found is untrusted, quoted only |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
