# edge-devices — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| produces | `reader.event.v1` | v1 |  |
| produces | `device.status.v1` (heartbeat, last-will) | v1 |  |
| produces | `sensor.reading.v1` | v1 | stub |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
