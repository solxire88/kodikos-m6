"""The Postgres proposal store against a throwaway migrated database.

Skipped unless TEST_DATABASE_URL is set. Simulated data only.
"""

import psycopg
import pytest

from barn_orchestrator.demo import build
from barn_orchestrator.store import PgProposalStore, PgRegistryStore, StoreRefused
from barn_testkit.db import migrated_database, require_test_db

SITE = "site-orch"
PARAMS = {
    "action": "promote",
    "model": {"name": "cow-behaviour", "version": "1.1.0"},
    "evidence": [{"type": "comparison", "id": "c1"}],
}


@pytest.fixture
def store():
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Sim barn')", (SITE,))
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES (%s, 'admin1', 'x', 'admin')",
                (SITE,),
            )
        yield PgProposalStore(url, SITE), url


def test_create_approve_and_mark_round_trip(store):
    s, url = store
    pid = s.create(PARAMS, "model_ops")
    assert s.approved() == []  # proposed is not approved
    with psycopg.connect(url, autocommit=True) as conn:  # what the API does
        conn.execute(
            "UPDATE agent_proposal SET status = 'approved', decided_by = 1, decided_at = now()"
            " WHERE id = %s",
            (pid,),
        )
    (row,) = s.approved()
    assert (row.id, row.action, row.model, row.decided_by) == (
        pid,
        "promote",
        ("cow-behaviour", "1.1.0"),
        "1",
    )
    s.mark(pid, "applied")
    assert s.approved() == []
    with psycopg.connect(url, autocommit=True) as conn:
        status, applied_at = conn.execute(
            "SELECT status, applied_at FROM agent_proposal WHERE id = %s", (pid,)
        ).fetchone()
    assert status == "applied" and applied_at is not None


def test_mark_never_touches_a_proposal_nobody_approved(store):
    s, url = store
    pid = s.create(PARAMS, "model_ops")
    s.mark(pid, "applied")
    with psycopg.connect(url, autocommit=True) as conn:
        assert conn.execute(
            "SELECT status FROM agent_proposal WHERE id = %s", (pid,)
        ).fetchone() == ("proposed",)


# ------------------------------------------------------------------ registry in Postgres


BASE, CAND = ("cow-behaviour", "1.0.0"), ("cow-behaviour", "1.1.0")


@pytest.fixture
def reg_store():
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Sim barn')", (SITE,))
            conn.execute(
                "INSERT INTO camera (site_id, cam_id, name) VALUES (%s, 'cam1', 'Sim cam')",
                (SITE,),
            )
        yield PgRegistryStore(url, SITE), url


def scalar(url, sql, *args):
    with psycopg.connect(url, autocommit=True) as conn:
        return conn.execute(sql, args).fetchall()


def test_an_empty_database_loads_an_empty_registry(reg_store):
    store, _ = reg_store
    assert store.load().models == {}


def test_models_bindings_and_schedules_survive_a_restart(reg_store):
    store, url = reg_store
    orch = build(frames=0)  # 1.0.0 live and bound, 1.1.0 in shadow
    orch.registry.add_schedule(BASE, "cam1", None, 5.0, "t")
    orch.registry.add_schedule(CAND, "cam1", "feed", 2.0, "t")
    store.save(orch.registry)
    store.save(orch.registry)  # saving twice changes nothing

    again = store.load()
    assert {k: m.state for k, m in again.models.items()} == {BASE: "live", CAND: "shadow"}
    assert again.models[BASE].manifest == orch.registry.models[BASE].manifest
    assert again.bindings == orch.registry.bindings
    assert [(s.key, s.cam_id, s.zone, s.fps, s.mode, s.enabled) for s in again.schedules] == [
        (BASE, "cam1", None, 5.0, "live", True),
        (CAND, "cam1", "feed", 2.0, "shadow", True),
    ]
    assert scalar(url, "SELECT count(*) FROM model_registry")[0][0] == 2
    assert scalar(url, "SELECT count(*) FROM model_schedule")[0][0] == 2


def test_promote_closes_the_old_binding_and_the_views_show_only_the_new_one(reg_store):
    store, url = reg_store
    orch = build(frames=0)
    store.save(orch.registry)
    orch.registry.apply("promote", CAND, {}, "t")
    store.save(orch.registry)
    views = scalar(url, "SELECT DISTINCT model_version FROM cfg_v_signal_binding")
    assert views == [("1.1.0",)]
    # History is kept: the 1.0.0 bindings were closed, not deleted.
    closed = scalar(url, "SELECT count(*) FROM signal_binding WHERE valid_to IS NOT NULL")
    assert closed[0][0] == 4
    assert scalar(url, "SELECT count(*) FROM signal_binding WHERE valid_to IS NULL")[0][0] == 4


def test_a_disabled_model_leaves_the_schedule_view_vision_reads(reg_store):
    store, url = reg_store
    orch = build(frames=0)
    orch.registry.add_schedule(BASE, "cam1", None, 5.0, "t")
    store.save(orch.registry)
    assert scalar(url, "SELECT model_version, mode FROM cfg_v_model_schedule") == [
        ("1.0.0", "live")
    ]
    orch.registry.transition(BASE, "disabled", "t")
    store.save(orch.registry)
    assert scalar(url, "SELECT * FROM cfg_v_model_schedule") == []
    assert scalar(url, "SELECT enabled FROM model_schedule") == [(False,)]
    assert scalar(url, "SELECT * FROM cfg_v_signal_binding") == []


def test_rollback_order_is_kept_across_a_restart(reg_store):
    store, _ = reg_store
    orch = build(frames=0)
    orch.registry.apply("promote", CAND, {}, "t")  # 1.0.0 retired, 1.1.0 live
    store.save(orch.registry)
    again = Orchestrator_from(store)
    again.apply("rollback", CAND, {}, "t")
    assert again.models[BASE].state == "live" and again.models[CAND].state == "disabled"


def Orchestrator_from(store):
    return store.load()


def test_a_schedule_for_a_camera_that_does_not_exist_is_refused_and_nothing_is_saved(reg_store):
    store, url = reg_store
    orch = build(frames=0)
    orch.registry.add_schedule(BASE, "no-such-cam", None, 5.0, "t")
    with pytest.raises(StoreRefused):
        store.save(orch.registry)
    assert scalar(url, "SELECT count(*) FROM model_registry")[0][0] == 0  # rolled back whole


def test_the_orchestrator_role_can_write_the_registry_and_nothing_else(reg_store):
    _, url = reg_store
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("SET ROLE barn_orchestrator")
        conn.execute("INSERT INTO model_registry (name, version, manifest) VALUES ('x', '1', '{}')")
        conn.execute("UPDATE model_registry SET state = 'shadow' WHERE name = 'x'")
        for sql in (
            "DELETE FROM model_registry WHERE name = 'x'",
            "UPDATE alert SET status = 'closed'",
            "INSERT INTO cow (site_id, cow_id) VALUES ('s', '1')",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(sql)
