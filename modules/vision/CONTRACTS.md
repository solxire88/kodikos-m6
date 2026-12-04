# vision — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| implements | `contracts/model-adapter/cow_model.py` (`CowModel`) and `model-manifest.schema.json` | v1 |  |
| produces | `cow.observation.v1` on `barn/{site}/cam/{cam_id}/obs/v1` | v1 |  |
| produces | `system.health.v1` on `barn/{site}/health/vision-{cam}/v1` | v1 |  |
| produces | `clip` rows | v1 | table |
| consumes | `cfg_v_camera_zone`, `cfg_v_model_schedule` | v1 | views |
| consumes | `sim.truth.v1` | v1 | mock adapter only |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
