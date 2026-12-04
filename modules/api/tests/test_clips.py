"""Clip bytes: the store reader (folder and S3) and the routes (needs TEST_DATABASE_URL)."""

from __future__ import annotations

import hashlib
import io
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from barn_api.app import create_app
from barn_api.clip_store import ClipMissing, open_clip, parse_range
from barn_api.security import hash_password
from barn_api.settings import Settings
from barn_contracts.http_models import Clip, Session
from barn_testkit.db import migrated_database, require_test_db

DATA = bytes(range(256)) * 40  # 10 240 bytes
SHA = hashlib.sha256(DATA).hexdigest()
KEY = f"{SHA[:2]}/{SHA}.mp4"
PASSWORD = "sim-password-123"


def test_parse_range():
    assert parse_range("bytes=0-99", 1000) == (0, 99)
    assert parse_range("bytes=900-", 1000) == (900, 999)
    assert parse_range("bytes=-100", 1000) == (900, 999)
    assert parse_range("bytes=0-5000", 1000) == (0, 999)  # clamped
    assert parse_range("bytes=2000-", 1000) is None  # unsatisfiable: send it all
    assert parse_range("bytes=0-1,5-9", 1000) is None and parse_range(None, 1000) is None
    assert parse_range("items=0-1", 1000) is None and parse_range("bytes=a-b", 1000) is None


def folder_settings(tmp_path: Path) -> Settings:
    (tmp_path / SHA[:2]).mkdir()
    (tmp_path / KEY).write_bytes(DATA)
    return Settings("site-test", "", tmp_path, "x" * 32, clip_store=tmp_path)


def test_folder_store_reads_all_or_a_range(tmp_path):
    s = folder_settings(tmp_path)
    assert b"".join(open_clip(s, KEY).chunks) == DATA
    part = open_clip(s, KEY, "bytes=10-19")
    assert (part.start, part.size, part.total) == (10, 10, len(DATA))
    assert b"".join(part.chunks) == DATA[10:20]


@pytest.mark.parametrize("key", ["../../etc/passwd", "ab/../x.mp4", "zz/" + "0" * 64 + ".mp4", ""])
def test_a_key_outside_the_content_address_shape_is_refused(tmp_path, key):
    with pytest.raises(ClipMissing):
        open_clip(folder_settings(tmp_path), key)


def test_a_missing_file_is_missing(tmp_path):
    s = Settings("site-test", "", tmp_path, "x" * 32, clip_store=tmp_path)
    with pytest.raises(ClipMissing):
        open_clip(s, KEY)


class FakeBody:
    def __init__(self, data: bytes):
        self.io = io.BytesIO(data)

    def iter_chunks(self, n):
        while block := self.io.read(n):
            yield block


class FakeS3:
    def __init__(self):
        self.asked: list[dict] = []

    def head_object(self, Bucket, Key):
        if Key != KEY:
            raise RuntimeError("404")
        return {"ContentLength": len(DATA)}

    def get_object(self, Bucket, Key, Range=None):
        self.asked.append({"Bucket": Bucket, "Key": Key, "Range": Range})
        if Range:
            a, b = Range[6:].split("-")
            return {"Body": FakeBody(DATA[int(a) : int(b) + 1])}
        return {"Body": FakeBody(DATA)}


def test_s3_store_reads_all_or_a_range_and_reports_missing(tmp_path):
    s = Settings(
        "site-test", "", tmp_path, "x" * 32, clip_s3_endpoint="http://s3:8333", clip_s3_bucket="b"
    )
    fake = FakeS3()
    assert b"".join(open_clip(s, KEY, s3_client=fake).chunks) == DATA
    part = open_clip(s, KEY, "bytes=100-199", s3_client=fake)
    assert b"".join(part.chunks) == DATA[100:200] and part.total == len(DATA)
    assert fake.asked[-1] == {"Bucket": "b", "Key": KEY, "Range": "bytes=100-199"}
    with pytest.raises(ClipMissing):
        open_clip(s, "00/" + "0" * 64 + ".mp4", s3_client=fake)


# ------------------------------------------------------------------ routes


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    store = tmp_path_factory.mktemp("clips")
    admin = require_test_db()
    with migrated_database(admin) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            for site in ("site-test", "other"):
                conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Barn')", (site,))
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES ('site-test', 'staff1', %s, 'staff')",
                (hash_password(PASSWORD),),
            )
            conn.execute(
                "INSERT INTO camera (site_id, cam_id, name) VALUES"
                " ('site-test', 'cam1', 'Feed'), ('other', 'camx', 'X')"
            )
            (store / SHA[:2]).mkdir()
            (store / KEY).write_bytes(DATA)
            other_sha = "0" * 64
            conn.execute(
                "INSERT INTO clip (site_id, cam_id, start_ts, end_ts, path, sha256, size_bytes)"
                " VALUES"
                " ('site-test', 'cam1', now() - interval '1 min', now(), %(p)s, %(s)s, %(n)s),"
                " ('site-test', 'cam1', now() - interval '1 min', now(), %(gone)s, %(o)s, 1),"
                " ('other', 'camx', now() - interval '1 min', now(), %(p)s, %(s)s, %(n)s)",
                {
                    "p": KEY,
                    "s": SHA,
                    "n": len(DATA),
                    "gone": f"{other_sha[:2]}/{other_sha}.mp4",
                    "o": other_sha,
                },
            )
        settings = Settings(
            "site-test", url, tmp_path_factory.mktemp("docs"), "x" * 32, clip_store=store
        )
        c = TestClient(create_app(settings))
        resp = c.post("/api/v1/auth/login", json={"username": "staff1", "password": PASSWORD})
        c.headers["Authorization"] = f"Bearer {Session.model_validate(resp.json()).token}"
        with psycopg.connect(url) as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM clip ORDER BY id").fetchall()]
        c.ids = ids  # type: ignore[attr-defined]
        yield c


def test_clip_metadata_has_no_path(client):
    resp = client.get(f"/api/v1/clips/{client.ids[0]}")
    assert resp.status_code == 200
    clip = Clip.model_validate(resp.json())
    assert clip.sha256 == SHA and "path" not in resp.json()


def test_content_is_the_mp4_with_its_checksum_as_etag(client):
    resp = client.get(f"/api/v1/clips/{client.ids[0]}/content")
    assert resp.status_code == 200 and resp.content == DATA
    assert resp.headers["content-type"] == "video/mp4" and resp.headers["etag"] == f'"{SHA}"'
    assert resp.headers["accept-ranges"] == "bytes"


def test_a_range_request_gets_206_and_the_right_bytes(client):
    resp = client.get(f"/api/v1/clips/{client.ids[0]}/content", headers={"Range": "bytes=5-14"})
    assert resp.status_code == 206 and resp.content == DATA[5:15]
    assert resp.headers["content-range"] == f"bytes 5-14/{len(DATA)}"


def test_missing_bytes_are_404_with_their_own_key(client):
    resp = client.get(f"/api/v1/clips/{client.ids[1]}/content")
    assert resp.status_code == 404 and resp.json()["key"] == "clip.content_missing"


def test_another_sites_clip_and_unknown_ids_are_404(client):
    assert client.get(f"/api/v1/clips/{client.ids[2]}").json()["key"] == "clip.not_found"
    assert client.get(f"/api/v1/clips/{client.ids[2]}/content").status_code == 404
    assert client.get("/api/v1/clips/999999").status_code == 404


def test_clips_need_a_session(client):
    other = TestClient(client.app)
    assert other.get(f"/api/v1/clips/{client.ids[0]}/content").status_code == 401
