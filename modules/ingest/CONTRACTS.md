# ingest — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| consumes | all MQTT v1 schemas (`contracts/mqtt/`) | v1 |  |
| consumes | `cfg_v_camera_zone`, `cfg_v_reader_zone`, `cfg_v_tag_cow`, `cfg_v_device_cow`, `cfg_v_signal_binding` | v1 | views |
| produces | `reader_event`, `track_obs`, `sensor_reading`, `device_status`, `system_health`, `data_gap`, `sim_truth` | v1 | tables |

Contract tests: `tests/contract/` validate this module's inputs and outputs against `contracts/` using `barn_contracts` and `barn_testkit.contracts.examples`.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
