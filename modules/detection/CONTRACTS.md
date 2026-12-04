# detection — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| consumes | `reader_event`, `track_obs`, `sensor_reading`, `data_gap`, records tables, `alert_suppression`, `alert_feedback` | v1 | tables |
| consumes | `cfg_v_signal_binding` | v1 | view |
| produces | `cow_feature_1min`, `alert` (+ `NOTIFY alert_changed`) | v1 | tables |
| produces | `alert.evidence` JSON shaped like OpenAPI `EvidenceItem[]` plus `reasons` | openapi 0.1 |  |
| produces | `system.health.v1` (`detection`) | v1 | Should |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
