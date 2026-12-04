-- Core relational tables (brief 4.1 and 4.2). Structure only; no business logic.
-- Conventions: site_id on every table, timestamptz in UTC, append-only record events,
-- soft deletes for notes and documents.

-- migrate:up
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ------------------------------------------------------------------ infrastructure
CREATE TABLE site (
    site_id     text PRIMARY KEY CHECK (site_id ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
    name        text NOT NULL,
    timezone    text NOT NULL DEFAULT 'Africa/Algiers',
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE camera (
    site_id      text NOT NULL REFERENCES site,
    cam_id       text NOT NULL,
    name         text NOT NULL,
    rtsp_path    text,               -- go2rtc source name, never credentials
    live_stream  text,               -- go2rtc stream name for WebRTC/MSE
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (site_id, cam_id)
);

CREATE TABLE reader (
    site_id     text NOT NULL REFERENCES site,
    reader_id   text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('feed_fence', 'gate')),
    tag_type    text NOT NULL CHECK (tag_type IN ('uhf_epc', 'lf_fdx_b', 'lf_hdx')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (site_id, reader_id)
);

CREATE TABLE zone (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL REFERENCES site,
    name        text NOT NULL,
    cam_id      text NOT NULL,
    roi         jsonb NOT NULL,      -- normalised polygon [[x, y], ...]
    reader_id   text,                -- camera-to-reader binding
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (site_id, name),
    FOREIGN KEY (site_id, cam_id) REFERENCES camera (site_id, cam_id),
    FOREIGN KEY (site_id, reader_id) REFERENCES reader (site_id, reader_id)
);

CREATE TABLE device (
    site_id     text NOT NULL REFERENCES site,
    device_id   text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('wearable', 'env_sensor', 'reader', 'camera')),
    vendor      text,
    model       text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (site_id, device_id)
);

-- ------------------------------------------------------------------ app
CREATE TABLE app_user (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id        text NOT NULL REFERENCES site,
    username       text NOT NULL UNIQUE,
    password_hash  text NOT NULL,
    display_name   text,
    locale         text NOT NULL DEFAULT 'ar' CHECK (locale IN ('en', 'ar')),
    role           text NOT NULL DEFAULT 'staff' CHECK (role IN ('staff', 'admin')),
    disabled       boolean NOT NULL DEFAULT false,
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_log (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id      text NOT NULL REFERENCES site,
    ts           timestamptz NOT NULL DEFAULT now(),
    user_id      bigint REFERENCES app_user,
    actor        text NOT NULL DEFAULT 'user',   -- user | system | agent:<name>
    action       text NOT NULL,
    entity_type  text NOT NULL,
    entity_id    text,
    details      jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX audit_log_entity_idx ON audit_log (entity_type, entity_id);

-- ------------------------------------------------------------------ cows and records
CREATE TABLE cow_group (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL REFERENCES site,
    name        text NOT NULL,
    UNIQUE (site_id, name)
);

CREATE TABLE cow (
    site_id            text NOT NULL REFERENCES site,
    cow_id             text NOT NULL CHECK (cow_id ~ '^[A-Za-z0-9_-]{1,32}$'),
    farm_number        text NOT NULL,
    name               text,
    birth_date         date,
    breed              text,
    sex                text NOT NULL DEFAULT 'female' CHECK (sex IN ('female', 'male')),
    dam_cow_id         text,
    dam_farm_number    text,
    sire               text,
    acquired_date      date,
    acquired_source    text,
    status             text NOT NULL CHECK (status IN ('lactating', 'dry', 'heifer', 'sold', 'deceased')),
    group_id           bigint REFERENCES cow_group,
    photo_document_id  bigint,          -- FK added after cow_document
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (site_id, cow_id),
    UNIQUE (site_id, farm_number)
);

CREATE TABLE cow_tag (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL,
    cow_id      text NOT NULL,
    tag_id      text NOT NULL,
    tag_type    text NOT NULL CHECK (tag_type IN ('uhf_epc', 'lf_fdx_b', 'lf_hdx', 'visual')),
    valid_from  timestamptz NOT NULL DEFAULT now(),
    valid_to    timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);
CREATE UNIQUE INDEX cow_tag_active_uq ON cow_tag (site_id, tag_id) WHERE valid_to IS NULL;
CREATE INDEX cow_tag_lookup_idx ON cow_tag (site_id, tag_id, valid_from);

CREATE TABLE device_assignment (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL,
    device_id   text NOT NULL,
    cow_id      text NOT NULL,
    valid_from  timestamptz NOT NULL DEFAULT now(),
    valid_to    timestamptz,
    FOREIGN KEY (site_id, device_id) REFERENCES device (site_id, device_id),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);
CREATE UNIQUE INDEX device_assignment_active_uq ON device_assignment (site_id, device_id) WHERE valid_to IS NULL;

CREATE TABLE cow_status_event (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id         text NOT NULL,
    cow_id          text NOT NULL,
    status          text NOT NULL CHECK (status IN ('lactating', 'dry', 'heifer', 'sold', 'deceased')),
    group_id        bigint REFERENCES cow_group,
    effective_date  date NOT NULL,
    author_id       bigint REFERENCES app_user,
    entry_source    text NOT NULL DEFAULT 'manual' CHECK (entry_source IN ('manual', 'import', 'agent_confirmed')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id)
);

CREATE TABLE repro_event (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id            text NOT NULL,
    cow_id             text NOT NULL,
    kind               text NOT NULL CHECK (kind IN ('heat_observed', 'insemination', 'pregnancy_check', 'calving', 'dry_off')),
    event_date         date NOT NULL,
    details            jsonb NOT NULL DEFAULT '{}',  -- e.g. {"result": "positive"}, {"sire": "..."}
    alert_id           bigint,                        -- FK added after alert
    corrects_event_id  bigint REFERENCES repro_event,
    author_id          bigint REFERENCES app_user,
    entry_source       text NOT NULL DEFAULT 'manual' CHECK (entry_source IN ('manual', 'import', 'agent_confirmed')),
    created_at         timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id)
);
CREATE INDEX repro_event_cow_idx ON repro_event (site_id, cow_id, event_date DESC);

CREATE TABLE health_event (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id            text NOT NULL,
    cow_id             text NOT NULL,
    kind               text NOT NULL CHECK (kind IN ('treatment', 'diagnosis', 'lameness_score', 'bcs', 'hoof_trim', 'vaccination')),
    event_date         date NOT NULL,
    details            jsonb NOT NULL DEFAULT '{}',
    alert_id           bigint,
    corrects_event_id  bigint REFERENCES health_event,
    author_id          bigint REFERENCES app_user,
    entry_source       text NOT NULL DEFAULT 'manual' CHECK (entry_source IN ('manual', 'import', 'agent_confirmed')),
    created_at         timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id)
);
CREATE INDEX health_event_cow_idx ON health_event (site_id, cow_id, event_date DESC);

CREATE TABLE milk_record (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id       text NOT NULL,
    cow_id        text NOT NULL,
    record_date   date NOT NULL,
    milk_kg       numeric(6, 2),
    fat_pct       numeric(4, 2),
    protein_pct   numeric(4, 2),
    scc           integer,
    entry_source  text NOT NULL DEFAULT 'import' CHECK (entry_source IN ('manual', 'import', 'agent_confirmed')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id),
    UNIQUE (site_id, cow_id, record_date)
);

-- ------------------------------------------------------------------ decisions
CREATE TABLE alert (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id          text NOT NULL REFERENCES site,
    cow_id           text,                         -- null for system alerts
    type             text NOT NULL CHECK (type IN ('possible_heat', 'possible_illness', 'possible_lameness', 'calving_watch', 'system')),
    severity         text NOT NULL CHECK (severity IN ('watch', 'warn', 'urgent')),
    score            double precision NOT NULL,
    status           text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'resolved', 'false_alarm')),
    title_key        text NOT NULL,
    title_params     jsonb NOT NULL DEFAULT '{}',
    evidence         jsonb NOT NULL,               -- signals, baseline band, coverage, record context
    rule_version     text NOT NULL,
    model_name       text,
    model_version    text,
    dedup_key        text NOT NULL,
    source           text NOT NULL CHECK (source IN ('real', 'sim')),
    opened_at        timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    closed_at        timestamptz,
    acknowledged_by  bigint REFERENCES app_user,
    acknowledged_at  timestamptz,
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id)
);
CREATE UNIQUE INDEX alert_dedup_open_uq ON alert (site_id, dedup_key) WHERE status IN ('open', 'acknowledged');
CREATE INDEX alert_status_idx ON alert (site_id, status, severity, score DESC);

ALTER TABLE repro_event ADD FOREIGN KEY (alert_id) REFERENCES alert;
ALTER TABLE health_event ADD FOREIGN KEY (alert_id) REFERENCES alert;

CREATE TABLE alert_feedback (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    alert_id    bigint NOT NULL REFERENCES alert,
    user_id     bigint NOT NULL REFERENCES app_user,
    label       text NOT NULL CHECK (label IN ('confirmed', 'false_alarm', 'vet_called')),
    comment     text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE alert_suppression (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL,
    cow_id      text NOT NULL,
    alert_type  text NOT NULL,
    reason      text NOT NULL CHECK (reason IN ('under_treatment', 'known_lame', 'other')),
    starts_at   timestamptz NOT NULL DEFAULT now(),
    ends_at     timestamptz NOT NULL,
    author_id   bigint REFERENCES app_user,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id),
    CHECK (ends_at > starts_at)
);

CREATE TABLE clip (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL,
    cam_id      text NOT NULL,
    start_ts    timestamptz NOT NULL,
    end_ts      timestamptz NOT NULL,
    path        text NOT NULL,               -- relative to the clip store, content-addressed
    sha256      text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    size_bytes  bigint,
    alert_id    bigint REFERENCES alert,
    retained    boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cam_id) REFERENCES camera (site_id, cam_id),
    CHECK (end_ts > start_ts)
);

CREATE TABLE model_registry (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        text NOT NULL,
    version     text NOT NULL,
    manifest    jsonb NOT NULL,              -- validates against model-manifest.schema.json
    state       text NOT NULL DEFAULT 'registered'
                CHECK (state IN ('registered', 'shadow', 'canary', 'live', 'disabled', 'retired')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (name, version)
);

CREATE TABLE signal_binding (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL REFERENCES site,
    signal      text NOT NULL,               -- a manifest capability, e.g. 'posture'
    model_id    bigint NOT NULL REFERENCES model_registry,
    valid_from  timestamptz NOT NULL DEFAULT now(),
    valid_to    timestamptz
);
CREATE UNIQUE INDEX signal_binding_active_uq ON signal_binding (site_id, signal) WHERE valid_to IS NULL;

CREATE TABLE model_schedule (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL,
    cam_id      text NOT NULL,
    zone_name   text,                        -- null = whole frame
    model_id    bigint NOT NULL REFERENCES model_registry,
    fps         real NOT NULL CHECK (fps > 0 AND fps <= 30),
    mode        text NOT NULL CHECK (mode IN ('live', 'shadow')),
    enabled     boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (site_id, cam_id) REFERENCES camera (site_id, cam_id)
);

CREATE TABLE agent_run (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id      text NOT NULL REFERENCES site,
    agent        text NOT NULL CHECK (agent IN ('supervisor', 'model_ops', 'herd_insights', 'records')),
    parent_id    uuid REFERENCES agent_run,
    trigger      text NOT NULL,              -- user_request | schedule | system_event
    locale       text CHECK (locale IN ('en', 'ar')),
    llm_model    text,
    status       text NOT NULL DEFAULT 'running'
                 CHECK (status IN ('running', 'ok', 'failed', 'postcheck_rejected', 'fallback')),
    input        jsonb NOT NULL DEFAULT '{}',
    output       jsonb,
    tool_calls   jsonb NOT NULL DEFAULT '[]', -- every call with params and source ids
    error        text,
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz
);

CREATE TABLE agent_citation (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       uuid NOT NULL REFERENCES agent_run,
    source_type  text NOT NULL CHECK (source_type IN ('event', 'note', 'document', 'alert', 'series', 'model', 'comparison')),
    source_id    text NOT NULL,
    page         integer,
    chunk        integer
);

CREATE TABLE agent_proposal (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id           text NOT NULL REFERENCES site,
    kind              text NOT NULL CHECK (kind IN ('model_action', 'record_draft')),
    created_by_agent  text NOT NULL CHECK (created_by_agent IN ('model_ops', 'records')),
    run_id            uuid REFERENCES agent_run,
    payload           jsonb NOT NULL,        -- create_proposal_params | create_draft_event_params
    evidence          jsonb NOT NULL DEFAULT '[]',
    summary_key       text NOT NULL,
    summary_params    jsonb NOT NULL DEFAULT '{}',
    status            text NOT NULL DEFAULT 'proposed'
                      CHECK (status IN ('proposed', 'approved', 'rejected', 'applied', 'failed')),
    decided_by        bigint REFERENCES app_user,
    decided_at        timestamptz,
    decision_comment  text,
    applied_at        timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (status IN ('proposed') OR decided_by IS NOT NULL OR status = 'failed')
);

CREATE TABLE briefing (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id       text NOT NULL REFERENCES site,
    locale        text NOT NULL CHECK (locale IN ('en', 'ar')),
    generated_by  text NOT NULL CHECK (generated_by IN ('agent', 'template')),
    run_id        uuid REFERENCES agent_run,
    content       jsonb NOT NULL,            -- sections with paragraphs and citations
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ notes and documents
CREATE TABLE cow_note (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id        text NOT NULL,
    cow_id         text NOT NULL,
    author_id      bigint REFERENCES app_user,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz,
    body           text NOT NULL,
    language       text CHECK (language IN ('en', 'ar')),
    category       text NOT NULL CHECK (category IN ('health', 'reproduction', 'feeding', 'behaviour', 'management', 'other')),
    pinned         boolean NOT NULL DEFAULT false,
    alert_id       bigint REFERENCES alert,
    agent_visible  boolean NOT NULL DEFAULT true,
    deleted_at     timestamptz,
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id)
);
CREATE INDEX cow_note_cow_idx ON cow_note (site_id, cow_id, created_at DESC);

CREATE TABLE cow_note_revision (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    note_id        bigint NOT NULL REFERENCES cow_note,
    previous_body  text NOT NULL,
    editor_id      bigint REFERENCES app_user,
    edited_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cow_document (
    id                     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id                text NOT NULL,
    cow_id                 text NOT NULL,
    uploader_id            bigint REFERENCES app_user,
    uploaded_at            timestamptz NOT NULL DEFAULT now(),
    filename               text NOT NULL,
    mime_type              text NOT NULL CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'text/plain')),
    size_bytes             bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 26214400),
    sha256                 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    storage_path           text NOT NULL,   -- content-addressed, relative to the document store
    category               text NOT NULL CHECK (category IN ('vet_report', 'lab_result', 'insemination_certificate', 'pedigree_certificate', 'treatment_record', 'photo', 'other')),
    document_date          date,
    language               text,
    alert_id               bigint REFERENCES alert,
    agent_visible          boolean NOT NULL DEFAULT true,
    extraction_status      text NOT NULL DEFAULT 'pending'
                           CHECK (extraction_status IN ('pending', 'processing', 'done', 'failed', 'skipped')),
    extraction_error       text,
    extraction_started_at  timestamptz,
    checksum_verified_at   timestamptz,
    deleted_at             timestamptz,
    FOREIGN KEY (site_id, cow_id) REFERENCES cow (site_id, cow_id)
);
CREATE INDEX cow_document_pending_idx ON cow_document (uploaded_at) WHERE extraction_status = 'pending';

ALTER TABLE cow ADD FOREIGN KEY (photo_document_id) REFERENCES cow_document;

CREATE TABLE doc_chunk (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id         text NOT NULL REFERENCES site,
    source_type     text NOT NULL CHECK (source_type IN ('note', 'document')),
    source_id       bigint NOT NULL,
    chunk_index     integer NOT NULL,
    page            integer,
    text            text NOT NULL,
    ocr_confidence  real CHECK (ocr_confidence IS NULL OR (ocr_confidence >= 0 AND ocr_confidence <= 1)),
    language        text,
    tsv             tsvector GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_type, source_id, chunk_index)
);
CREATE INDEX doc_chunk_tsv_idx ON doc_chunk USING gin (tsv);
CREATE INDEX doc_chunk_trgm_idx ON doc_chunk USING gin (text gin_trgm_ops);

-- migrate:down
DROP TABLE IF EXISTS doc_chunk;
ALTER TABLE IF EXISTS cow DROP CONSTRAINT IF EXISTS cow_photo_document_id_fkey;
DROP TABLE IF EXISTS cow_document;
DROP TABLE IF EXISTS cow_note_revision;
DROP TABLE IF EXISTS cow_note;
DROP TABLE IF EXISTS briefing;
DROP TABLE IF EXISTS agent_proposal;
DROP TABLE IF EXISTS agent_citation;
DROP TABLE IF EXISTS agent_run;
DROP TABLE IF EXISTS model_schedule;
DROP TABLE IF EXISTS signal_binding;
DROP TABLE IF EXISTS model_registry;
DROP TABLE IF EXISTS clip;
DROP TABLE IF EXISTS alert_suppression;
DROP TABLE IF EXISTS alert_feedback;
ALTER TABLE IF EXISTS repro_event DROP CONSTRAINT IF EXISTS repro_event_alert_id_fkey;
ALTER TABLE IF EXISTS health_event DROP CONSTRAINT IF EXISTS health_event_alert_id_fkey;
DROP TABLE IF EXISTS alert;
DROP TABLE IF EXISTS milk_record;
DROP TABLE IF EXISTS health_event;
DROP TABLE IF EXISTS repro_event;
DROP TABLE IF EXISTS cow_status_event;
DROP TABLE IF EXISTS device_assignment;
DROP TABLE IF EXISTS cow_tag;
DROP TABLE IF EXISTS cow;
DROP TABLE IF EXISTS cow_group;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS app_user;
DROP TABLE IF EXISTS device;
DROP TABLE IF EXISTS zone;
DROP TABLE IF EXISTS reader;
DROP TABLE IF EXISTS camera;
DROP TABLE IF EXISTS site;
