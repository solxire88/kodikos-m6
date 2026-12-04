"""Sample reference documents: their content rules, the loader, and the worker indexing them."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import psycopg
import pytest

from barn_docs_worker.main import main
from barn_docs_worker.samples import SAMPLES_DIR, load_samples, sample_files
from barn_docs_worker.worker import drain
from barn_testkit.db import migrated_database, require_test_db

TOPICS = {"lameness", "fever", "heat", "calving", "udder"}
VET = {"en": "veterinarian", "ar": "الطبيب البيطري"}
SIMULATED = {"en": "Simulated", "ar": "محاكاة"}
# Finder only (brief 3.5): the samples describe signs, what to look at and when to call a vet.
# They must not give doses, drug names or withdrawal periods.
FORBIDDEN = re.compile(
    r"\b(mg|ml|ml/kg|iu|dose|dosage|withdrawal|antibiotic|penicillin|oxytetracycline|"
    r"ketoprofen|meloxicam|flunixin)\b|جرعة|مضاد حيوي|مضادات حيوية|بنسلين",
    re.I,
)


def test_every_topic_has_both_languages():
    found = {(p.stem.split("-")[1], lang) for p, lang in sample_files()}
    assert found == {(t, lang) for t in TOPICS for lang in ("en", "ar")}


@pytest.mark.parametrize("path,lang", sample_files(), ids=lambda v: getattr(v, "name", v))
def test_sample_says_it_is_simulated_sends_to_a_vet_and_gives_no_dose(path: Path, lang: str):
    text = path.read_text(encoding="utf-8")
    assert SIMULATED[lang] in text
    assert VET[lang] in text
    assert not FORBIDDEN.search(text), FORBIDDEN.search(text)
    assert len(text) < 1800  # a document is a few chunks, quotable
    if lang == "ar":
        assert not re.search(r"[A-Za-z]{3,}", text)


class FakeApi(BaseHTTPRequestHandler):
    library: ClassVar[list[dict]] = []
    uploads: ClassVar[list[tuple[str, str]]] = []

    def log_message(self, *args):  # silence
        pass

    def _send(self, code: int, body: object) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        body = self.rfile.read(length)
        if self.path == "/api/v1/auth/login":
            ok = json.loads(body) == {"username": "admin", "password": "pw"}
            return self._send(200, {"token": "t0"}) if ok else self._send(401, {})
        assert self.headers["Authorization"] == "Bearer t0"
        assert self.path == "/api/v1/reference-documents"
        name = re.search(rb'filename="([^"]+)"', body).group(1).decode()
        lang = re.search(rb'name="language"\r\n\r\n(\w+)', body).group(1).decode()
        FakeApi.uploads.append((name, lang))
        FakeApi.library.append({"filename": name})
        self._send(201, {"id": len(FakeApi.library)})

    def do_GET(self):
        assert self.headers["Authorization"] == "Bearer t0"
        self._send(200, FakeApi.library)


@pytest.fixture
def api():
    FakeApi.library, FakeApi.uploads = [], []
    server = HTTPServer(("127.0.0.1", 0), FakeApi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_loader_uploads_each_sample_once_with_its_language(api):
    total = len(sample_files())
    assert load_samples(api, "admin", "pw") == (total, 0)
    assert len(FakeApi.uploads) == total
    assert ("sample-lameness-ar.txt", "ar") in FakeApi.uploads
    assert load_samples(api, "admin", "pw") == (0, total)  # again: nothing new
    assert len(FakeApi.uploads) == total


def test_cli_needs_credentials_and_reports_a_bad_login(api, monkeypatch):
    monkeypatch.delenv("SAMPLES_USERNAME", raising=False)
    monkeypatch.delenv("SAMPLES_PASSWORD", raising=False)
    assert main(["--load-samples", api]) == 2
    monkeypatch.setenv("SAMPLES_USERNAME", "admin")
    monkeypatch.setenv("SAMPLES_PASSWORD", "wrong")
    assert main(["--load-samples", api]) == 1
    monkeypatch.setenv("SAMPLES_PASSWORD", "pw")
    assert main(["--load-samples", api]) == 0


def test_worker_indexes_a_reference_document_that_belongs_to_no_cow(tmp_path: Path):
    import hashlib

    data = (SAMPLES_DIR / "sample-lameness-en.txt").read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    (tmp_path / digest[:2]).mkdir()
    (tmp_path / digest[:2] / digest).write_bytes(data)
    admin_url = require_test_db()
    with migrated_database(admin_url) as url, psycopg.connect(url, autocommit=True) as conn:
        conn.execute("INSERT INTO site (site_id, name) VALUES ('site-ref', 'Ref barn')")
        doc = conn.execute(
            "INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes, sha256,"
            " storage_path, category, language) VALUES ('site-ref', NULL,"
            " 'sample-lameness-en.txt', 'text/plain', %s, %s, %s, 'reference', 'en')"
            " RETURNING id",
            (len(data), digest, f"{digest[:2]}/{digest}"),
        ).fetchone()[0]
        assert drain(conn, tmp_path) == 1
        assert conn.execute(
            "SELECT extraction_status FROM cow_document WHERE id = %s", (doc,)
        ).fetchone() == ("done",)
        hits = conn.execute(
            "SELECT filename, text FROM agent_v_reference_chunk WHERE tsv @@"
            " websearch_to_tsquery('simple', 'hooves or lameness')"
        ).fetchall()
        assert hits and hits[0][0] == "sample-lameness-en.txt"
        assert "veterinarian" in " ".join(h[1] for h in hits)
