# simulator — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| produces | `cow.observation.v1` on `barn/{site}/cam/{cam_id}/obs/v1` | v1 |  |
| produces | `reader.event.v1` on `barn/{site}/reader/{reader_id}/read/v1` | v1 |  |
| produces | `device.status.v1` on reader and device status topics | v1 | heartbeat + last-will |
| produces | `sensor.reading.v1` on `barn/{site}/device/{device_id}/reading/v1` | v1 | Should |
| produces | `system.health.v1` on `barn/{site}/health/simulator/v1` | v1 |  |
| produces | `sim.truth.v1` on `barn/{site}/sim/truth/v1` | v1 | sim only |
| produces | records CSV for `POST /imports/records` | openapi 0.1 |  |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
