# MQTT topics (v1)

Broker: Eclipse Mosquitto. Every client authenticates (username and password from env). Payloads are UTF-8 JSON that validate against the schema named in the `schema` field.

`{site}` = `site_id`. IDs in topic segments match `common.v1#/$defs/entity_id` and must equal the ID inside the payload.

| Topic | Publisher | Subscribers | Schema | QoS | Retained |
| --- | --- | --- | --- | --- | --- |
| `barn/{site}/cam/{cam_id}/obs/v1` | `vision`, `simulator` | `ingest` | `cow.observation.v1` | 1 | no |
| `barn/{site}/reader/{reader_id}/read/v1` | `edge-devices`, `simulator` | `ingest` | `reader.event.v1` | 1 | no |
| `barn/{site}/reader/{reader_id}/status/v1` | `edge-devices`, `simulator` (heartbeat + last-will) | `ingest` | `device.status.v1` | 1 | yes |
| `barn/{site}/device/{device_id}/reading/v1` | wearables / sensors directly, `edge-devices` stub, `simulator` | `ingest` | `sensor.reading.v1` | 1 | no |
| `barn/{site}/device/{device_id}/status/v1` | wearables / sensors directly, `simulator` (heartbeat + last-will) | `ingest` | `device.status.v1` | 1 | yes |
| `barn/{site}/health/{component}/v1` | `vision`, `ingest`, `detection`, `orchestrator`, `infra` host check, `simulator` | `ingest` | `system.health.v1` | 1 | yes |
| `barn/{site}/sim/truth/v1` | `simulator` only | `ingest` (writes `sim_truth`), `vision` mock adapter | `sim.truth.v1` | 1 | no |

## Rules

- **Same topics for real and simulated data.** Downstream cannot tell them apart except by `source`.
- **QoS 1 everywhere.** MQTT redelivers, so every consumer is idempotent (see idempotency keys in each schema description).
- **Last-will:** devices set their will on their `status` topic with a `device.status.v1` payload, `status: offline`, `last_will: true`, retained.
- **Heartbeat:** every 30 s by default (`heartbeat_interval_s`). Ingest marks a device silent after 3 missed intervals.
- **Late data** is accepted and stored by event time (`ts`). Devices buffer and replay after outages.
- **Unknown fields** must be ignored by consumers (tolerant reader). Producers must only send fields defined in the schema.
- **Live alerts are not on MQTT.** Detection writes `alert` rows and `NOTIFY alert_changed`; the API forwards them as SSE.
- **Versioning:** the `/v1` suffix and `schema` field change together. A `v2` schema gets a `/v2` topic; publishers dual-publish until all subscribers migrate.

## Wildcard subscriptions used by ingest

```
barn/+/cam/+/obs/v1
barn/+/reader/+/read/v1
barn/+/reader/+/status/v1
barn/+/device/+/reading/v1
barn/+/device/+/status/v1
barn/+/health/+/v1
barn/+/sim/truth/v1
```
