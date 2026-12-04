"""Static checks (always) and an up -> down -> up integration test (with TEST_DATABASE_URL)."""

import re

import pytest

from barn_testkit.db import migrated_database, migration_files, require_test_db, split_migration

CONTRACT_TABLES = {
    "site", "camera", "reader", "zone", "device", "app_user", "audit_log", "cow_group", "cow",
    "cow_tag", "device_assignment", "cow_status_event", "repro_event", "health_event",
    "milk_record", "alert", "alert_feedback", "alert_suppression", "clip", "model_registry",
    "signal_binding", "model_schedule", "agent_run", "agent_citation", "agent_proposal",
    "briefing", "cow_note", "cow_note_revision", "cow_document", "doc_chunk", "reader_event",
    "track_obs", "sensor_reading", "device_status", "system_health", "data_gap",
    "cow_feature_1min", "sim_truth",
}  # fmt: skip
CONTRACT_VIEWS = {
    "cfg_v_camera_zone", "cfg_v_reader_zone", "cfg_v_model_schedule", "cfg_v_signal_binding",
    "cfg_v_tag_cow", "cfg_v_device_cow", "agent_v_attention", "agent_v_alert_evidence",
    "agent_v_cow_event", "agent_v_cow_summary", "agent_v_cow_note", "agent_v_cow_document",
    "agent_v_doc_chunk", "agent_v_cow_feature_daily", "agent_v_reference_chunk",
}  # fmt: skip


def test_migration_names_are_dbmate_style():
    for f in migration_files():
        assert re.fullmatch(r"\d{14}_[a-z0-9_]+\.sql", f.name), f.name


def test_every_migration_has_up_and_down():
    for f in migration_files():
        up, down = split_migration(f)
        assert up.strip(), f"{f.name}: empty up"
        assert down.strip(), f"{f.name}: empty down"


def test_every_table_has_site_id_or_parent():
    sql = "\n".join(split_migration(f)[0] for f in migration_files())
    child_tables = {"alert_feedback", "cow_note_revision", "agent_citation", "model_registry"}
    for t in CONTRACT_TABLES - child_tables:
        body = re.search(rf"CREATE TABLE {t} \((.*?)\n\);", sql, re.DOTALL)
        assert body and "site_id" in body.group(1), f"{t} has no site_id"


@pytest.mark.db
def test_up_down_up_on_timescaledb():
    admin = require_test_db()
    import psycopg

    with migrated_database(admin, apply_down_check=True) as url, psycopg.connect(url) as conn:
        tables = {
            r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        }
        views = {
            r[0] for r in conn.execute("SELECT viewname FROM pg_views WHERE schemaname='public'")
        }
        assert tables >= CONTRACT_TABLES, CONTRACT_TABLES - tables
        assert views >= CONTRACT_VIEWS, CONTRACT_VIEWS - views
        hyper = {
            r[0]
            for r in conn.execute("SELECT hypertable_name FROM timescaledb_information.hypertables")
        }
        assert {"reader_event", "track_obs", "sensor_reading", "cow_feature_1min"} <= hyper
