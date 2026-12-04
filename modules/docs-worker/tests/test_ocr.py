"""OCR (real Tesseract on generated images), checksum job and health heartbeat."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from barn_contracts import errors
from barn_docs_worker.checksums import verify_checksums
from barn_docs_worker.extract import ExtractionError, extract, ocr_image, parse_tsv, tesseract_bin
from barn_docs_worker.health import INTERVAL_S, Health
from barn_docs_worker.worker import drain
from barn_testkit.db import migrated_database, require_test_db

FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
needs_ocr = pytest.mark.skipif(
    tesseract_bin() is None or not FONT.exists() or shutil.which("pdftoppm") is None,
    reason="needs tesseract, pdftoppm and the DejaVu font",
)


def render(path: Path, text: str, fmt: str = "PNG") -> Path:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1400, 420), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(FONT), 44)
    for i, line in enumerate(text.split("\n")):
        draw.text((40, 40 + i * 80), line, fill="black", font=font)
    img.save(path, fmt)
    return path


@pytest.fixture(autouse=True)
def english_only(monkeypatch):
    monkeypatch.setenv("TESSERACT_LANGS", "eng")  # the test machine may lack Arabic data


TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    "1\t1\t0\t0\t0\t0\t0\t0\t100\t100\t-1\t\n"
    "5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t96.0\tCow\n"
    "5\t1\t1\t1\t1\t2\t0\t0\t10\t10\t90.0\t0412\n"
    "5\t1\t1\t1\t2\t1\t0\t0\t10\t10\t80.0\tlame\n"
    "5\t1\t2\t1\t1\t1\t0\t0\t10\t10\t70.0\tNext\n"
    "5\t1\t2\t1\t1\t2\t0\t0\t10\t10\t-1\t \n"
)


def test_parse_tsv_keeps_lines_and_paragraphs_and_averages_confidence():
    text, conf = parse_tsv(TSV)
    assert text == "Cow 0412\nlame\n\nNext"
    assert conf == pytest.approx(0.84)


def test_parse_tsv_with_no_words_gives_no_confidence():
    assert parse_tsv("level\tpage_num\n") == ("", None)


@needs_ocr
def test_photo_text_is_read_with_a_confidence(tmp_path):
    img = render(tmp_path / "note.png", "Cow 0412 vet report\nLameness rear left")
    page = ocr_image(img)
    assert "0412" in page.text and "Lameness" in page.text
    assert page.confidence is not None and page.confidence > 0.7


@needs_ocr
def test_scanned_pdf_goes_through_ocr_per_page(tmp_path):
    from PIL import Image

    a = Image.open(render(tmp_path / "a.png", "Page one lab result 0412"))
    b = Image.open(render(tmp_path / "b.png", "Page two treatment 0412"))
    pdf = tmp_path / "scan.pdf"
    a.save(pdf, "PDF", save_all=True, append_images=[b])
    pages = extract(pdf, "application/pdf")
    assert [p.number for p in pages] == [1, 2]
    assert "lab" in pages[0].text.lower() and "treatment" in pages[1].text.lower()
    assert all(p.confidence and p.confidence > 0.7 for p in pages)


@needs_ocr
def test_a_blank_image_is_empty_not_an_error(tmp_path):
    from PIL import Image

    blank = tmp_path / "blank.png"
    Image.new("RGB", (400, 200), "white").save(blank)
    with pytest.raises(ExtractionError) as err:
        extract(blank, "image/png")
    assert err.value.key == "extraction.empty"


@needs_ocr
def test_missing_language_data_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("TESSERACT_LANGS", "nosuchlang")
    img = render(tmp_path / "x.png", "hello")
    with pytest.raises(ExtractionError) as err:
        ocr_image(img)
    assert err.value.key == "extraction.ocr_language_missing"


def test_missing_tesseract_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("TESSERACT", "")
    monkeypatch.setattr("barn_docs_worker.extract.shutil.which", lambda _: None)
    with pytest.raises(ExtractionError) as err:
        ocr_image(tmp_path / "x.png")
    assert err.value.key == "extraction.tool_missing"


# --- health ---


class FakePaho:
    def __init__(self, cid):
        self.sent, self.will = [], None

    def username_pw_set(self, *a):
        pass

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, json.loads(payload), qos, retain)

    def connect_async(self, *a, **k):
        pass

    def loop_start(self):
        pass

    def loop_stop(self):
        pass

    def disconnect(self):
        pass

    def publish(self, topic, payload, qos, retain):
        self.sent.append((topic, json.loads(payload), retain))


def test_heartbeat_is_valid_retained_and_rate_limited():
    now = [100.0]
    paho = FakePaho("x")
    health = Health(
        site_id="site-dev", host="mq", client_factory=lambda _: paho, clock=lambda: now[0]
    )
    assert errors("system.health.v1", paho.will[1]) == [] and paho.will[1]["status"] == "down"
    assert health.beat("ok", []) is False  # broker not connected yet
    health.connected = True
    checks = [
        {"name": "db", "status": "ok"},
        {"name": "queue_pending", "status": "ok", "value": 2.0},
    ]
    assert health.beat("ok", checks) is True
    assert health.beat("ok", checks) is False  # too soon
    now[0] += INTERVAL_S
    assert health.beat("degraded", checks) is True
    topic, payload, retain = paho.sent[0]
    assert topic == "barn/site-dev/health/docs-worker/v1" and retain is True
    assert errors("system.health.v1", payload) == []


# --- checksum job (needs a database) ---

SITE, COW = "site-test", "C0412"


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    with migrated_database(require_test_db()) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES (%s, 'Test barn')", (SITE,))
            conn.execute(
                "INSERT INTO cow (site_id, cow_id, farm_number, status)"
                " VALUES (%s, %s, '0412', 'lactating')",
                (SITE, COW),
            )
        yield url


@pytest.fixture
def admin(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DELETE FROM doc_chunk")
        conn.execute("UPDATE cow SET photo_document_id = NULL")
        conn.execute("DELETE FROM cow_document")
        yield conn


@pytest.fixture
def worker(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("SET ROLE barn_docs_worker")
        yield conn


def add(admin, store: Path, data: bytes, *, write=True) -> int:
    sha = hashlib.sha256(data).hexdigest()
    rel = f"{sha[:2]}/{sha}"
    if write:
        (store / sha[:2]).mkdir(exist_ok=True)
        (store / rel).write_bytes(data)
    row = admin.execute(
        "INSERT INTO cow_document (site_id, cow_id, filename, mime_type, size_bytes, sha256,"
        " storage_path, category) VALUES (%s, %s, 'f.txt', 'text/plain', %s, %s, %s, 'other')"
        " RETURNING id",
        (SITE, COW, len(data), sha, rel),
    ).fetchone()
    return row[0]


def state(admin, doc: int):
    return admin.execute(
        "SELECT extraction_status, extraction_error, checksum_verified_at IS NOT NULL"
        " FROM cow_document WHERE id = %s",
        (doc,),
    ).fetchone()


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")
def test_checksum_job_stamps_good_files_and_flags_bad_ones(admin, worker, tmp_path):
    good = add(admin, tmp_path, b"good file")
    tampered = add(admin, tmp_path, b"original")
    missing = add(admin, tmp_path, b"gone", write=False)
    sha = hashlib.sha256(b"original").hexdigest()
    (tmp_path / sha[:2] / sha).write_bytes(b"changed on disk")
    drain(worker, tmp_path)  # extraction stamps good files too; clear that to test the job
    admin.execute("UPDATE cow_document SET checksum_verified_at = NULL, extraction_status = 'done'")
    result = verify_checksums(worker, tmp_path)
    assert dict(result) == {"ok": 1, "mismatch": 1, "missing": 1}
    assert state(admin, good) == ("done", None, True)
    assert state(admin, tampered)[:2] == ("failed", "extraction.checksum_mismatch")
    assert state(admin, missing)[:2] == ("failed", "extraction.file_missing")


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")
def test_recently_verified_files_are_not_checked_again(admin, worker, tmp_path):
    doc = add(admin, tmp_path, b"fresh")
    admin.execute("UPDATE cow_document SET checksum_verified_at = now() WHERE id = %s", (doc,))
    assert dict(verify_checksums(worker, tmp_path)) == {}
    admin.execute("UPDATE cow_document SET checksum_verified_at = now() - interval '8 days'")
    assert dict(verify_checksums(worker, tmp_path)) == {"ok": 1}
