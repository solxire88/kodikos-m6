# Contracts changelog

Format: one entry per contract-change PR. Newest first. Mark each item `added`, `changed` (additive only within a major) or `breaking` (new major file).

## 2026-12-05 — live detections stream

- added `http/openapi.yaml`: `GET /cameras/{cam_id}/detections/stream` (SSE, event `detections`, heartbeat), schemas `DetectionFrame`, `DetectionTrack`. The API relays `cow.observation.v1` messages (no new MQTT topic); shadow frames are not relayed.

## 2026-12-05 — reference library

- added `http/openapi.yaml`: `GET|POST /reference-documents`, `GET /agent-tools/search_reference_documents`, schemas `ReferenceDocument`, `ReferenceDocumentUpload`.
- added `agent-tools`: tool `search_reference_documents` (agent `herd_insights`; query and limit, no cow).
- changed (additive) `db`: `cow_document.category` accepts `reference`; `cow_document.cow_id` may be NULL only for that category; new view `agent_v_reference_chunk`; `agent_v_cow_document` and `agent_v_doc_chunk` leave reference documents out so their meaning is unchanged. Migration `20261205000000_reference_documents.sql`.

## 2026-12-04 — initial v1 (scaffold)

- added `mqtt/schemas/common.v1` shared definitions.
- added `cow.observation.v1`, `reader.event.v1`, `device.status.v1`, `sensor.reading.v1`, `system.health.v1`, `sim.truth.v1`.
- added `mqtt/topics.md`, including `barn/{site}/device/{device_id}/status/v1` for wearable heartbeats (not in the original topic list).
- added `http/openapi.yaml` v0.1.0 (draft; endpoints may still change without a major bump until v1.0.0).
- added `model-adapter/model-manifest.schema.json` (manifest v1) and `cow_model.py` protocol.
- added `agent-tools/tools.schema.json` (tool call envelope with per-agent allowlists).
- added `db/README.md` and `db/views.md`.
