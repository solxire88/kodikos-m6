# Contracts changelog

Format: one entry per contract-change PR. Newest first. Mark each item `added`, `changed` (additive only within a major) or `breaking` (new major file).

## 2026-12-04 — initial v1 (scaffold)

- added `mqtt/schemas/common.v1` shared definitions.
- added `cow.observation.v1`, `reader.event.v1`, `device.status.v1`, `sensor.reading.v1`, `system.health.v1`, `sim.truth.v1`.
- added `mqtt/topics.md`, including `barn/{site}/device/{device_id}/status/v1` for wearable heartbeats (not in the original topic list).
- added `http/openapi.yaml` v0.1.0 (draft; endpoints may still change without a major bump until v1.0.0).
- added `model-adapter/model-manifest.schema.json` (manifest v1) and `cow_model.py` protocol.
- added `agent-tools/tools.schema.json` (tool call envelope with per-agent allowlists).
- added `db/README.md` and `db/views.md`.
