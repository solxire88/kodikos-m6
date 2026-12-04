-- Roles, contract views and NOTIFY triggers (contracts/db/README.md, contracts/db/views.md).
-- Roles are NOLOGIN here; infra grants LOGIN + password from env at deploy time.

-- migrate:up
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['barn_api', 'barn_ingest', 'barn_detection', 'barn_vision',
                             'barn_orchestrator', 'barn_agent_ro', 'barn_docs_worker']
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
END $$;

-- ------------------------------------------------------------------ config views
CREATE VIEW cfg_v_camera_zone AS
SELECT c.site_id, c.cam_id, c.rtsp_path, z.name AS zone_name, z.roi, z.reader_id
FROM camera c
LEFT JOIN zone z ON z.site_id = c.site_id AND z.cam_id = c.cam_id;

CREATE VIEW cfg_v_reader_zone AS
SELECT r.site_id, r.reader_id, r.kind AS reader_kind, z.name AS zone_name, z.cam_id, z.roi
FROM reader r
LEFT JOIN zone z ON z.site_id = r.site_id AND z.reader_id = r.reader_id;

CREATE VIEW cfg_v_model_schedule AS
SELECT s.site_id, s.cam_id, s.zone_name, m.name AS model_name, m.version AS model_version, s.fps, s.mode
FROM model_schedule s
JOIN model_registry m ON m.id = s.model_id
WHERE s.enabled AND m.state NOT IN ('disabled', 'retired');

CREATE VIEW cfg_v_signal_binding AS
SELECT b.site_id, b.signal, m.name AS model_name, m.version AS model_version
FROM signal_binding b
JOIN model_registry m ON m.id = b.model_id
WHERE b.valid_to IS NULL;

CREATE VIEW cfg_v_tag_cow AS
SELECT site_id, tag_id, tag_type, cow_id, valid_from, valid_to FROM cow_tag;

CREATE VIEW cfg_v_device_cow AS
SELECT a.site_id, a.device_id, d.kind AS device_kind, a.cow_id, a.valid_from, a.valid_to
FROM device_assignment a
JOIN device d ON d.site_id = a.site_id AND d.device_id = a.device_id;

-- ------------------------------------------------------------------ agent views (honour agent_visible)
CREATE VIEW agent_v_attention AS
SELECT row_number() OVER (
           PARTITION BY a.site_id
           ORDER BY CASE a.severity WHEN 'urgent' THEN 3 WHEN 'warn' THEN 2 ELSE 1 END DESC, a.score DESC
       ) AS rank,
       a.id AS alert_id, a.site_id, a.cow_id, a.type AS alert_type, a.severity, a.score, a.status,
       a.opened_at, a.evidence -> 'reasons' AS reasons
FROM alert a
WHERE a.status IN ('open', 'acknowledged') AND a.cow_id IS NOT NULL;

CREATE VIEW agent_v_alert_evidence AS
SELECT a.id AS alert_id, a.site_id, a.cow_id, a.type AS alert_type, a.severity, a.rule_version,
       a.evidence, a.opened_at
FROM alert a;

CREATE VIEW agent_v_cow_event AS
SELECT 'repro_event:' || id AS event_id, site_id, cow_id, event_date::timestamptz AS ts, kind, details
FROM repro_event
UNION ALL
SELECT 'health_event:' || id, site_id, cow_id, event_date::timestamptz, kind, details
FROM health_event
UNION ALL
SELECT 'cow_status_event:' || id, site_id, cow_id, effective_date::timestamptz, 'status_change',
       jsonb_build_object('status', status, 'group_id', group_id)
FROM cow_status_event;

CREATE VIEW agent_v_cow_summary AS
WITH repro AS (
    SELECT site_id, cow_id,
           count(*) FILTER (WHERE kind = 'calving')           AS parity,
           max(event_date) FILTER (WHERE kind = 'calving')      AS last_calving_date,
           max(event_date) FILTER (WHERE kind = 'insemination') AS last_insemination_date,
           max(event_date) FILTER (WHERE kind = 'pregnancy_check' AND details ->> 'result' = 'positive') AS last_positive_check
    FROM repro_event
    GROUP BY site_id, cow_id
)
SELECT c.cow_id, c.site_id, c.farm_number, c.name, c.breed, c.birth_date, c.status,
       g.name AS group_name,
       COALESCE(r.parity, 0) AS parity,
       r.last_calving_date,
       CASE WHEN c.status = 'lactating' AND r.last_calving_date IS NOT NULL
            THEN current_date - r.last_calving_date END AS days_in_milk,
       r.last_insemination_date,
       CASE WHEN r.last_positive_check >= r.last_insemination_date
            THEN r.last_insemination_date + 283 END AS expected_calving_date
FROM cow c
LEFT JOIN cow_group g ON g.id = c.group_id
LEFT JOIN repro r ON r.site_id = c.site_id AND r.cow_id = c.cow_id
WHERE c.status NOT IN ('sold', 'deceased');

CREATE VIEW agent_v_cow_note AS
SELECT id AS note_id, site_id, cow_id, created_at AS ts, category, language, pinned, alert_id, body
FROM cow_note
WHERE agent_visible AND deleted_at IS NULL;

CREATE VIEW agent_v_cow_document AS
SELECT id AS document_id, site_id, cow_id, uploaded_at, category, document_date, language,
       filename, mime_type, extraction_status, alert_id
FROM cow_document
WHERE agent_visible AND deleted_at IS NULL;

CREATE VIEW agent_v_doc_chunk AS
SELECT ch.id AS chunk_id, ch.site_id, d.cow_id, ch.source_type, ch.source_id, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_document d ON ch.source_type = 'document' AND d.id = ch.source_id
WHERE d.agent_visible AND d.deleted_at IS NULL
UNION ALL
SELECT ch.id, ch.site_id, n.cow_id, ch.source_type, ch.source_id, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_note n ON ch.source_type = 'note' AND n.id = ch.source_id
WHERE n.agent_visible AND n.deleted_at IS NULL;

CREATE VIEW agent_v_cow_feature_daily AS
SELECT site_id, cow_id, bucket AS day, metric, avg_value AS value, coverage
FROM cow_feature_1d;

-- ------------------------------------------------------------------ grants
GRANT USAGE ON SCHEMA public TO barn_api, barn_ingest, barn_detection, barn_vision,
    barn_orchestrator, barn_agent_ro, barn_docs_worker;

-- api: reads everything except sim_truth, writes app tables
GRANT SELECT ON ALL TABLES IN SCHEMA public TO barn_api;
REVOKE SELECT ON sim_truth FROM barn_api;
GRANT INSERT, UPDATE ON site, camera, reader, zone, device, app_user, audit_log, cow_group, cow,
    cow_tag, device_assignment, cow_status_event, repro_event, health_event, milk_record,
    alert_suppression, alert_feedback, cow_note, cow_note_revision, cow_document, agent_proposal
    TO barn_api;
GRANT UPDATE (status, acknowledged_by, acknowledged_at, updated_at) ON alert TO barn_api;

-- ingest
GRANT SELECT ON cfg_v_camera_zone, cfg_v_reader_zone, cfg_v_signal_binding, cfg_v_tag_cow,
    cfg_v_device_cow, camera, reader, zone, device, data_gap TO barn_ingest;
GRANT INSERT ON reader_event, track_obs, sensor_reading, device_status, system_health, sim_truth TO barn_ingest;
GRANT INSERT, UPDATE ON data_gap TO barn_ingest;

-- detection (no sim_truth)
GRANT SELECT ON reader_event, track_obs, sensor_reading, device_status, system_health, data_gap,
    cow, cow_group, cow_tag, device_assignment, cow_status_event, repro_event, health_event, milk_record,
    alert_suppression, alert, alert_feedback, cow_feature_1min, cow_feature_1h, cow_feature_1d,
    cfg_v_signal_binding, cfg_v_reader_zone TO barn_detection;
GRANT INSERT, UPDATE ON alert, cow_feature_1min TO barn_detection;

-- vision
GRANT SELECT ON cfg_v_camera_zone, cfg_v_model_schedule, cfg_v_signal_binding TO barn_vision;
GRANT INSERT, UPDATE ON clip TO barn_vision;

-- orchestrator
GRANT SELECT ON cfg_v_camera_zone, cfg_v_reader_zone, cfg_v_model_schedule, cfg_v_signal_binding,
    track_obs, reader_event, clip, camera, zone, agent_proposal TO barn_orchestrator;
GRANT INSERT, UPDATE ON model_registry, signal_binding, model_schedule TO barn_orchestrator;
GRANT SELECT ON model_registry, signal_binding, model_schedule TO barn_orchestrator;
GRANT INSERT ON agent_proposal TO barn_orchestrator;
GRANT UPDATE (status, applied_at) ON agent_proposal TO barn_orchestrator;

-- agents: views only, plus their own logs
GRANT SELECT ON agent_v_attention, agent_v_alert_evidence, agent_v_cow_event, agent_v_cow_summary,
    agent_v_cow_note, agent_v_cow_document, agent_v_doc_chunk, agent_v_cow_feature_daily TO barn_agent_ro;
GRANT INSERT, UPDATE ON agent_run TO barn_agent_ro;
GRANT INSERT ON agent_citation, briefing TO barn_agent_ro;

-- docs-worker
GRANT SELECT ON cow_document, cow_note TO barn_docs_worker;
GRANT UPDATE (extraction_status, extraction_error, extraction_started_at, checksum_verified_at)
    ON cow_document TO barn_docs_worker;
GRANT SELECT, INSERT, UPDATE, DELETE ON doc_chunk TO barn_docs_worker;

-- ------------------------------------------------------------------ NOTIFY triggers
CREATE FUNCTION notify_row_id() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify(TG_ARGV[0], NEW.id::text);
    RETURN NEW;
END $$;

CREATE TRIGGER alert_changed_notify AFTER INSERT OR UPDATE ON alert
    FOR EACH ROW EXECUTE FUNCTION notify_row_id('alert_changed');
CREATE TRIGGER proposal_changed_notify AFTER INSERT OR UPDATE ON agent_proposal
    FOR EACH ROW EXECUTE FUNCTION notify_row_id('proposal_changed');
CREATE TRIGGER document_pending_notify AFTER INSERT ON cow_document
    FOR EACH ROW EXECUTE FUNCTION notify_row_id('document_pending');

-- migrate:down
DROP TRIGGER IF EXISTS document_pending_notify ON cow_document;
DROP TRIGGER IF EXISTS proposal_changed_notify ON agent_proposal;
DROP TRIGGER IF EXISTS alert_changed_notify ON alert;
DROP FUNCTION IF EXISTS notify_row_id();

DROP VIEW IF EXISTS agent_v_cow_feature_daily, agent_v_doc_chunk, agent_v_cow_document,
    agent_v_cow_note, agent_v_cow_summary, agent_v_cow_event, agent_v_alert_evidence, agent_v_attention;
DROP VIEW IF EXISTS cfg_v_device_cow, cfg_v_tag_cow, cfg_v_signal_binding, cfg_v_model_schedule,
    cfg_v_reader_zone, cfg_v_camera_zone;

DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['barn_api', 'barn_ingest', 'barn_detection', 'barn_vision',
                             'barn_orchestrator', 'barn_agent_ro', 'barn_docs_worker']
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON SCHEMA public FROM %I', r);
        END IF;
    END LOOP;
END $$;
-- Roles are cluster-wide and may be shared by other databases; drop them manually if needed.
