# infra — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| provides | `mqtt/topics.md` broker and auth | v1 | QoS 1, retained status/health topics |
| provides | DB server for `contracts/db` | v1 | runs `modules/db` migrations via dbmate |
| produces | `system.health.v1` (`edge-host`) | v1 | Should |

Contract tests: `tests/test_infra.sh` checks that Compose and Mosquitto config match `contracts/mqtt/topics.md` rules (auth on, no anonymous).

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
