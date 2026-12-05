# web — contracts

| Direction | Contract | Version | Notes |
| --- | --- | --- | --- |
| consumes | `contracts/http/openapi.yaml` via `@barn/contracts` types | 0.1.0 |  |
| consumes | go2rtc WebRTC/MSE stream names from `GET /config/cameras` | 0.1.0 |  |
| consumes | `GET /cameras/{cam_id}/detections/stream` (`DetectionFrame`) | 0.1.0 | cow boxes over the live video; added 2026-12-05 |

Contract tests: `src/contract.test.ts` type-checks fixtures against `@barn/contracts`; the mock server is generated from `openapi.yaml`, so the UI is always built against the contract.

Changing any of these: follow [`docs/contracts/README.md`](../../docs/contracts/README.md), then update this file.
