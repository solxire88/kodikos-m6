# Database views (contract)

Read-only views that decouple consumers from table layout. Created in `modules/db/migrations`. Column lists below are the contract; adding columns is additive, removing or renaming is breaking (create `*_v2`).

## Agent views (`barn_agent_ro`)

All agent views **honour `agent_visible`** and exclude soft-deleted rows. They expose source IDs so every claim can be cited. Note and document text is untrusted data.

| View | Columns | Filter |
| --- | --- | --- |
| `agent_v_attention` | `rank, alert_id, site_id, cow_id, alert_type, severity, score, status, opened_at, reasons` | open + acknowledged alerts, ranked by severity then score |
| `agent_v_alert_evidence` | `alert_id, site_id, cow_id, alert_type, severity, rule_version, evidence, opened_at` | all alerts |
| `agent_v_cow_summary` | `cow_id, site_id, farm_number, name, breed, birth_date, status, group_name, parity, last_calving_date, days_in_milk, last_insemination_date, expected_calving_date` | cows not deleted |
| `agent_v_cow_event` | `event_id, site_id, cow_id, ts, kind, details` | union of `repro_event`, `health_event`, `cow_status_event`; `event_id` is `<table>:<id>` |
| `agent_v_cow_note` | `note_id, site_id, cow_id, ts, category, language, pinned, alert_id, body` | `agent_visible AND NOT deleted` |
| `agent_v_cow_document` | `document_id, site_id, cow_id, uploaded_at, category, document_date, language, filename, mime_type, extraction_status, alert_id` | `agent_visible AND NOT deleted`, cow documents only (not reference documents) |
| `agent_v_doc_chunk` | `chunk_id, site_id, cow_id, source_type, source_id, chunk_index, page, text, ocr_confidence, language, tsv` | parent note/document visible and not deleted; reference documents are not here |
| `agent_v_reference_chunk` | `chunk_id, site_id, document_id, filename, chunk_index, page, text, ocr_confidence, language, tsv` | chunks of reference-library documents (`category = 'reference'`, no cow), visible and not deleted |
| `agent_v_cow_feature_daily` | `site_id, cow_id, day, metric, value, coverage` | from `cow_feature_1d` |

## Config views (`barn_vision`, `barn_orchestrator`, `barn_ingest`)

| View | Columns | Used by |
| --- | --- | --- |
| `cfg_v_camera_zone` | `site_id, cam_id, rtsp_path, zone_name, roi, reader_id` | vision (ROIs), ingest (binding rule), orchestrator |
| `cfg_v_reader_zone` | `site_id, reader_id, reader_kind, zone_name, cam_id, roi` | ingest (binding rule: tracks inside the reader's ROI within ~2 s) |
| `cfg_v_model_schedule` | `site_id, cam_id, zone_name, model_name, model_version, fps, mode` (`live`/`shadow`) | vision (which model runs where, at what rate) |
| `cfg_v_signal_binding` | `site_id, signal, model_name, model_version` | ingest and detection (one authoritative model per signal) |
| `cfg_v_tag_cow` | `site_id, tag_id, tag_type, cow_id, valid_from, valid_to` | ingest (tag-to-cow mapping) |
| `cfg_v_device_cow` | `site_id, device_id, device_kind, cow_id, valid_from, valid_to` | ingest (wearable-to-cow mapping) |
