"""Cameras, zones and readers against a throwaway migrated database (needs TEST_DATABASE_URL)."""

from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from barn_api.app import create_app
from barn_api.security import hash_password
from barn_api.settings import Settings
from barn_contracts.http_models import Camera, Reader, Session, Zone
from barn_testkit.db import migrated_database, require_test_db

PASSWORD = "sim-password-123"


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES ('site-test', 'Test barn')")
            conn.execute("INSERT INTO site (site_id, name) VALUES ('other', 'Other barn')")
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES ('site-test', 'staff1', %s, 'staff')",
                (hash_password(PASSWORD),),
            )
            conn.execute(
                "INSERT INTO camera (site_id, cam_id, name, live_stream) VALUES"
                " ('site-test', 'cam1', 'Feed alley', 'cam1'), ('site-test', 'cam2', 'Gate', NULL),"
                " ('other', 'camx', 'Not ours', 'camx')"
            )
            conn.execute(
                "INSERT INTO reader (site_id, reader_id, kind, tag_type) VALUES"
                " ('site-test', 'r-feed', 'feed_fence', 'uhf_epc'),"
                " ('site-test', 'r-free', 'gate', 'lf_fdx_b')"
            )
            conn.execute(
                "INSERT INTO zone (site_id, name, cam_id, roi, reader_id) VALUES"
                " ('site-test', 'feed_alley', 'cam1', '[[0,0],[1,0],[1,0.5]]', 'r-feed')"
            )
            conn.execute(
                "INSERT INTO device_status (site_id, device_id, device_kind, ts, status, source)"
                " VALUES ('site-test', 'cam1', 'camera', now(), 'online', 'sim')"
            )
        settings = Settings(
            site_id="site-test",
            database_url=url,
            document_store=tmp_path_factory.mktemp("docs"),
            session_secret="x" * 32,
        )
        c = TestClient(create_app(settings))
        resp = c.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
        c.headers["Authorization"] = f"Bearer {Session.model_validate(resp.json()).token}"
        yield c


def test_cameras_with_status_and_a_stream_name_for_every_camera(client):
    resp = client.get("/api/v1/config/cameras")
    assert resp.status_code == 200
    cams = {c.cam_id: c for c in map(Camera.model_validate, resp.json())}
    assert set(cams) == {"cam1", "cam2"}  # never another site's camera
    assert (cams["cam1"].live_stream, cams["cam1"].status) == ("cam1", "ok")
    assert (cams["cam2"].live_stream, cams["cam2"].status) == ("cam2", "unknown")


def test_zones_carry_the_polygon_and_reader(client):
    (zone,) = map(Zone.model_validate, client.get("/api/v1/config/zones").json())
    assert (zone.name, zone.cam_id, zone.reader_id) == ("feed_alley", "cam1", "r-feed")
    assert len(zone.roi) == 3


def test_readers_show_their_zone(client):
    readers = {
        r.reader_id: r
        for r in map(Reader.model_validate, client.get("/api/v1/config/readers").json())
    }
    assert readers["r-feed"].zone == "feed_alley" and readers["r-free"].zone is None


@pytest.mark.parametrize("path", ["cameras", "zones", "readers"])
def test_config_needs_a_session(client, path):
    resp = TestClient(client.app).get(f"/api/v1/config/{path}")
    assert resp.status_code == 401
