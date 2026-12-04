"""Role permissions match contracts/db/README.md (Roles and Tables sections).

Each case runs as one barn_* role inside a transaction that is always rolled back.
"allow" means the statement runs; "deny" means Postgres raises InsufficientPrivilege.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

pytestmark = pytest.mark.db

NOW = "now()"
RUN_ID = "00000000-0000-4000-8000-000000000001"
SHA = "a" * 64

AGENT_VIEWS = [
    "agent_v_attention", "agent_v_alert_evidence", "agent_v_cow_event", "agent_v_cow_summary",
    "agent_v_cow_note", "agent_v_cow_document", "agent_v_doc_chunk", "agent_v_cow_feature_daily",
    "agent_v_reference_chunk",
]  # fmt: skip

INSERT_READER_EVENT = (
    "INSERT INTO reader_event (site_id, ts, source, reader_id, antenna, tag_id, tag_type, rssi)"
    " VALUES ('site-dev', now(), 'sim', 'reader-feed-1', 1, 'E28011606000000000000000',"
    " 'uhf_epc', -55) ON CONFLICT DO NOTHING"
)
INSERT_ALERT = (
    "INSERT INTO alert (site_id, cow_id, type, severity, score, title_key, evidence,"
    " rule_version, dedup_key, source) VALUES ('site-dev', '4101', 'possible_heat', 'watch',"
    " 0.5, 'alert.heat.title', '{}', 'v0', 'role-test-%s', 'sim') RETURNING id"
)
INSERT_FEATURE = (
    "INSERT INTO cow_feature_1min (site_id, ts, cow_id, metric, value, coverage, source)"
    " VALUES ('site-dev', date_trunc('minute', now()), '4100', 'feeding_s', 30, 1, 'sim')"
    " ON CONFLICT (site_id, cow_id, metric, ts) DO UPDATE SET value = EXCLUDED.value"
)

ALLOW, DENY = "allow", "deny"

# fmt: off
CASES: list[tuple[str, str, str]] = [
    # ---------------------------------------------------------------- agents: views only
    *[("barn_agent_ro", f"SELECT * FROM {v} LIMIT 1", ALLOW) for v in AGENT_VIEWS],
    *[
        ("barn_agent_ro", f"SELECT * FROM {t} LIMIT 1", DENY)
        for t in ["cow", "cow_note", "cow_document", "doc_chunk", "alert", "app_user",
                  "sim_truth", "sensor_reading", "agent_proposal"]
    ],
    ("barn_agent_ro", "INSERT INTO agent_run (site_id, agent, trigger) VALUES"
     " ('site-dev', 'herd_insights', 'user_request') RETURNING id", ALLOW),
    ("barn_agent_ro", "UPDATE agent_run SET status = 'ok', finished_at = now()"
     f" WHERE id = '{RUN_ID}'", ALLOW),
    ("barn_agent_ro", "INSERT INTO agent_citation (run_id, source_type, source_id) VALUES"
     f" ('{RUN_ID}', 'note', '1') RETURNING id", ALLOW),
    ("barn_agent_ro", "INSERT INTO briefing (site_id, locale, generated_by, run_id, content)"
     f" VALUES ('site-dev', 'ar', 'agent', '{RUN_ID}', '{{}}') RETURNING id", ALLOW),
    ("barn_agent_ro", INSERT_ALERT % "agent", DENY),
    ("barn_agent_ro", "INSERT INTO agent_proposal (site_id, kind, created_by_agent, payload,"
     " summary_key) VALUES ('site-dev', 'record_draft', 'records', '{}', 'x.y')", DENY),
    ("barn_agent_ro", "UPDATE cow_note SET body = 'x'", DENY),
    ("barn_agent_ro", "SELECT tool_calls FROM agent_run LIMIT 1", DENY),  # id column only
    ("barn_agent_ro", "SELECT content FROM briefing LIMIT 1", DENY),
    # ---------------------------------------------------------------- detection
    ("barn_detection", "SELECT * FROM sim_truth LIMIT 1", DENY),
    *[
        ("barn_detection", f"SELECT * FROM {t} LIMIT 1", ALLOW)
        for t in ["reader_event", "track_obs", "sensor_reading", "data_gap", "cow",
                  "repro_event", "health_event", "alert_suppression", "alert_feedback",
                  "cow_feature_1h", "cow_feature_1d", "cfg_v_signal_binding"]
    ],
    ("barn_detection", INSERT_ALERT % "det", ALLOW),
    ("barn_detection", "UPDATE alert SET score = 0.9, updated_at = now() WHERE id = {alert_id}",
     ALLOW),
    ("barn_detection", INSERT_FEATURE, ALLOW),
    ("barn_detection", INSERT_READER_EVENT, DENY),
    ("barn_detection", "SELECT * FROM cow_note LIMIT 1", DENY),
    ("barn_detection", "UPDATE cow SET name = 'x' WHERE cow_id = '4100'", DENY),
    # ---------------------------------------------------------------- ingest
    ("barn_ingest", INSERT_READER_EVENT, ALLOW),
    ("barn_ingest", "INSERT INTO sensor_reading (site_id, ts, source, device_id, cow_id, metric,"
     " value, unit) VALUES ('site-dev', now(), 'sim', 'wear-4100', '4100', 'body_temp_c', 38.6,"
     " 'degC') ON CONFLICT DO NOTHING", ALLOW),
    ("barn_ingest", "INSERT INTO device_status (site_id, ts, source, device_id, device_kind,"
     " status) VALUES ('site-dev', now(), 'sim', 'reader-feed-1', 'reader', 'online')"
     " ON CONFLICT DO NOTHING", ALLOW),
    ("barn_ingest", "INSERT INTO system_health (site_id, ts, component, status) VALUES"
     " ('site-dev', now(), 'ingest', 'ok') ON CONFLICT DO NOTHING", ALLOW),
    ("barn_ingest", "INSERT INTO track_obs (site_id, ts, source, cam_id, frame_seq, track_id,"
     " model_name, model_version, bbox) VALUES ('site-dev', now(), 'sim', 'cam1', 1, 1,"
     " 'cow-behav', '0.0.0-mock', '{0,0,1,1}') ON CONFLICT DO NOTHING", ALLOW),
    ("barn_ingest", "INSERT INTO sim_truth (site_id, ts, scenario_id, kind, payload) VALUES"
     " ('site-dev', now(), 's1', 'heat', '{}')", ALLOW),
    ("barn_ingest", "INSERT INTO data_gap (site_id, scope, from_ts, reason_key) VALUES"
     " ('site-dev', 'reader-feed-1', now(), 'health.reader.silent') RETURNING id", ALLOW),
    ("barn_ingest", "UPDATE data_gap SET to_ts = now() WHERE scope = 'reader-feed-1'"
     " AND to_ts IS NULL", ALLOW),
    *[
        ("barn_ingest", f"SELECT * FROM {t} LIMIT 1", ALLOW)
        for t in ["cfg_v_tag_cow", "cfg_v_device_cow", "cfg_v_reader_zone", "cfg_v_camera_zone"]
    ],
    ("barn_ingest", INSERT_ALERT % "ingest", DENY),
    ("barn_ingest", "SELECT * FROM cow_note LIMIT 1", DENY),
    ("barn_ingest", "SELECT * FROM app_user LIMIT 1", DENY),
    ("barn_ingest", "UPDATE cow SET name = 'x' WHERE cow_id = '4100'", DENY),
    # ---------------------------------------------------------------- api
    *[
        ("barn_api", f"SELECT * FROM {t} LIMIT 1", ALLOW)
        for t in ["cow", "alert", "reader_event", "cow_feature_1d", "agent_run", "doc_chunk",
                  "app_user", "agent_v_attention", "agent_v_reference_chunk"]
    ],
    ("barn_api", "SELECT * FROM sim_truth LIMIT 1", DENY),
    ("barn_api", "INSERT INTO cow_note (site_id, cow_id, body, category) VALUES"
     " ('site-dev', '4100', 'x', 'health') RETURNING id", ALLOW),
    ("barn_api", "INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes,"
     f" sha256, storage_path, category) VALUES ('site-dev', '4100', 'a.pdf', 'application/pdf',"
     f" 10, '{SHA}', 'aa/{SHA}', 'vet_report') RETURNING id", ALLOW),
    ("barn_api", "INSERT INTO repro_event (site_id, cow_id, kind, event_date) VALUES"
     " ('site-dev', '4100', 'heat_observed', current_date) RETURNING id", ALLOW),
    ("barn_api", "UPDATE alert SET status = 'acknowledged', acknowledged_at = now(),"
     " updated_at = now() WHERE id = {alert_id}", ALLOW),
    ("barn_api", "UPDATE alert SET score = 1 WHERE id = {alert_id}", DENY),
    ("barn_api", INSERT_ALERT % "api", DENY),
    ("barn_api", INSERT_READER_EVENT, DENY),
    ("barn_api", "INSERT INTO doc_chunk (site_id, source_type, source_id, chunk_index, text)"
     " VALUES ('site-dev', 'note', 1, 0, 'x')", DENY),
    ("barn_api", "DELETE FROM cow_note WHERE id = {note_id}", DENY),
    ("barn_api", "DELETE FROM repro_event WHERE id = 1", DENY),
    # ---------------------------------------------------------------- vision
    *[
        ("barn_vision", f"SELECT * FROM {v} LIMIT 1", ALLOW)
        for v in ["cfg_v_camera_zone", "cfg_v_model_schedule", "cfg_v_signal_binding"]
    ],
    ("barn_vision", "INSERT INTO clip (site_id, cam_id, start_ts, end_ts, path, sha256) VALUES"
     f" ('site-dev', 'cam1', now(), now() + interval '10 s', 'c/{SHA}.mp4', '{SHA}')"
     " RETURNING id", ALLOW),
    ("barn_vision", "UPDATE clip SET retained = true WHERE id = {clip_id}", ALLOW),
    ("barn_vision", "SELECT path FROM clip LIMIT 1", DENY),  # id column only
    *[
        ("barn_vision", f"SELECT * FROM {t} LIMIT 1", DENY)
        for t in ["cow", "track_obs", "alert", "camera"]
    ],
    # ---------------------------------------------------------------- orchestrator
    *[
        ("barn_orchestrator", f"SELECT * FROM {t} LIMIT 1", ALLOW)
        for t in ["track_obs", "reader_event", "clip", "cfg_v_model_schedule", "agent_proposal",
                  "model_registry"]
    ],
    ("barn_orchestrator", "INSERT INTO model_registry (name, version, manifest) VALUES"
     " ('cow-behav', '0.0.1-mock', '{}') RETURNING id", ALLOW),
    ("barn_orchestrator", "INSERT INTO agent_proposal (site_id, kind, created_by_agent, payload,"
     " summary_key) VALUES ('site-dev', 'model_action', 'model_ops', '{}', 'proposal.promote')"
     " RETURNING id", ALLOW),
    ("barn_orchestrator", "UPDATE agent_proposal SET status = 'applied', applied_at = now()"
     " WHERE id = {proposal_id}", ALLOW),
    ("barn_orchestrator", "UPDATE agent_proposal SET decided_by = 1 WHERE id = {proposal_id}",
     DENY),
    ("barn_orchestrator", "SELECT * FROM cow LIMIT 1", DENY),
    ("barn_orchestrator", INSERT_ALERT % "orch", DENY),
    # ---------------------------------------------------------------- docs-worker
    ("barn_docs_worker", "SELECT * FROM cow_document LIMIT 1", ALLOW),
    ("barn_docs_worker", "SELECT * FROM cow_note LIMIT 1", ALLOW),
    ("barn_docs_worker", "SELECT id FROM cow_document WHERE extraction_status = 'pending'"
     " ORDER BY uploaded_at FOR UPDATE SKIP LOCKED LIMIT 1", ALLOW),
    ("barn_docs_worker", "UPDATE cow_document SET extraction_status = 'done' WHERE id = {doc_id}",
     ALLOW),
    ("barn_docs_worker", "UPDATE cow_document SET agent_visible = false WHERE id = {doc_id}", DENY),
    ("barn_docs_worker", "INSERT INTO doc_chunk (site_id, source_type, source_id, chunk_index,"
     " text) VALUES ('site-dev', 'document', {doc_id}, 0, 'x') RETURNING id", ALLOW),
    ("barn_docs_worker", "DELETE FROM doc_chunk WHERE source_id = {doc_id}", ALLOW),
    ("barn_docs_worker", "SELECT * FROM alert LIMIT 1", DENY),
    ("barn_docs_worker", "SELECT * FROM cow LIMIT 1", DENY),
]
# fmt: on


@pytest.fixture(scope="module")
def db(seeded_db) -> Iterator[tuple[str, dict[str, int]]]:
    """Seeded DB plus one row of each kind the cases update, created as the owner."""
    import psycopg

    with psycopg.connect(seeded_db) as conn:
        ids = {
            "alert_id": conn.execute(INSERT_ALERT % "fixture").fetchone()[0],
            "note_id": conn.execute(
                "INSERT INTO cow_note (site_id, cow_id, body, category) VALUES"
                " ('site-dev', '4100', 'fixture', 'other') RETURNING id"
            ).fetchone()[0],
            "doc_id": conn.execute(
                "INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes,"
                " sha256, storage_path, category) VALUES ('site-dev', '4100', 'f.pdf',"
                f" 'application/pdf', 10, '{SHA}', 'f', 'other') RETURNING id"
            ).fetchone()[0],
            "clip_id": conn.execute(
                "INSERT INTO clip (site_id, cam_id, start_ts, end_ts, path, sha256) VALUES"
                f" ('site-dev', 'cam1', now(), now() + interval '1 s', 'f', '{SHA}') RETURNING id"
            ).fetchone()[0],
            "proposal_id": conn.execute(
                "INSERT INTO agent_proposal (site_id, kind, created_by_agent, payload,"
                " summary_key, status, decided_by, decided_at) SELECT 'site-dev',"
                " 'model_action', 'model_ops', '{}', 'x.y', 'approved', id, now()"
                " FROM app_user WHERE username = 'admin' RETURNING id"
            ).fetchone()[0],
        }
        conn.execute(
            "INSERT INTO agent_run (id, site_id, agent, trigger) VALUES"
            f" ('{RUN_ID}', 'site-dev', 'herd_insights', 'user_request')"
        )
    yield seeded_db, ids


def _fill(sql: str, ids: dict[str, int]) -> str:
    for key, value in ids.items():
        sql = sql.replace("{" + key + "}", str(value))
    return sql


def _case_id(case: tuple[str, str, str]) -> str:
    role, sql, expected = case
    return f"{role.removeprefix('barn_')}-{expected}-{' '.join(sql.split()[:4])}"


@pytest.mark.parametrize(("role", "sql", "expected"), CASES, ids=[_case_id(c) for c in CASES])
def test_role_permission(db, role: str, sql: str, expected: str):
    import psycopg
    from psycopg import errors as pgerr

    url, ids = db
    with psycopg.connect(url) as conn, conn.transaction(force_rollback=True):
        conn.execute(f"SET LOCAL ROLE {role}")
        try:
            conn.execute(_fill(sql, ids))
            outcome = ALLOW
        except pgerr.InsufficientPrivilege as exc:
            outcome = DENY
            detail = str(exc).splitlines()[0]
        assert outcome == expected, f"{role} should {expected}: {sql}" + (
            f" ({detail})" if outcome == DENY else ""
        )
