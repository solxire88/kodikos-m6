from pathlib import Path

import pytest

from barn_docs_worker.chunking import chunk_pages, detect_language
from barn_docs_worker.extract import (
    ExtractionError,
    Page,
    clean,
    extract,
    pdftotext_bin,
    resolve,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
needs_pdftotext = pytest.mark.skipif(pdftotext_bin() is None, reason="pdftotext not installed")


def test_clean_drops_nul_and_squeezes_whitespace():
    assert clean("a\x00b  \t c\r\n\n\n\n d \x07") == "ab c\n\nd"


@pytest.mark.parametrize(
    ("text", "lang"),
    [("Milk yield low", "en"), ("الحليب ناقص 0412", "ar"), ("2026-12-01 39.6", None)],
)
def test_detect_language(text, lang):
    assert detect_language(text) == lang


def test_short_page_is_one_chunk_with_its_page():
    chunks = chunk_pages([Page(3, "one\n\ntwo")])
    assert [(c.index, c.page, c.text, c.language) for c in chunks] == [(0, 3, "one\n\ntwo", "en")]


def test_paragraphs_pack_up_to_limit_and_never_cross_pages():
    pages = [Page(1, "aaaa\n\nbbbb\n\ncccc"), Page(2, "dddd")]
    chunks = chunk_pages(pages, limit=10)
    assert [(c.index, c.page, c.text) for c in chunks] == [
        (0, 1, "aaaa\n\nbbbb"),
        (1, 1, "cccc"),
        (2, 2, "dddd"),
    ]


def test_long_paragraph_splits_at_whitespace():
    words = " ".join(["word"] * 50)  # 249 chars
    chunks = chunk_pages([Page(None, words)], limit=40)
    assert all(len(c.text) <= 40 for c in chunks)
    assert " ".join(c.text for c in chunks) == words


def test_unbroken_text_is_hard_cut():
    chunks = chunk_pages([Page(None, "x" * 25)], limit=10)
    assert [len(c.text) for c in chunks] == [10, 10, 5]


def test_document_language_overrides_detection():
    assert chunk_pages([Page(None, "Milk")], language="ar")[0].language == "ar"
    assert chunk_pages([Page(None, "Milk")], language="fr")[0].language == "en"


def test_resolve_refuses_paths_outside_the_store(tmp_path):
    (tmp_path / "store").mkdir()
    (tmp_path / "secret.txt").write_text("x")
    (tmp_path / "store" / "ok.txt").write_text("x")
    assert resolve(tmp_path / "store", "ok.txt") is not None
    assert resolve(tmp_path / "store", "../secret.txt") is None
    assert resolve(tmp_path / "store", "missing.txt") is None


@needs_pdftotext
def test_text_pdf_keeps_page_numbers():
    pages = extract(FIXTURES / "vet_report_sim.pdf", "application/pdf")
    assert [p.number for p in pages] == [1, 2]
    assert "ketosis" in pages[0].text
    assert "Follow-up" in pages[1].text


@needs_pdftotext
def test_pdf_without_text_needs_ocr_when_ocr_is_off(monkeypatch):
    monkeypatch.setenv("OCR", "off")
    with pytest.raises(ExtractionError) as err:
        extract(FIXTURES / "blank_scan_sim.pdf", "application/pdf")
    assert err.value.key == "extraction.needs_ocr"


@needs_pdftotext
def test_broken_pdf_is_unreadable(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    with pytest.raises(ExtractionError) as err:
        extract(bad, "application/pdf")
    assert err.value.key == "extraction.pdf_unreadable"


def test_missing_pdftotext_is_reported(monkeypatch):
    monkeypatch.setenv("PDFTOTEXT", "")
    monkeypatch.setattr("barn_docs_worker.extract.shutil.which", lambda _: None)
    with pytest.raises(ExtractionError) as err:
        extract(FIXTURES / "vet_report_sim.pdf", "application/pdf")
    assert err.value.key == "extraction.tool_missing"


def test_arabic_text_file():
    pages = extract(FIXTURES / "lab_result_ar_sim.txt", "text/plain")
    chunks = chunk_pages(pages)
    assert pages[0].number is None
    assert chunks[0].language == "ar"
    assert "0412" in chunks[0].text


def test_images_wait_when_ocr_is_off(tmp_path, monkeypatch):
    monkeypatch.setenv("OCR", "off")
    img = tmp_path / "x.png"
    img.write_bytes(b"\x89PNG")
    with pytest.raises(ExtractionError) as err:
        extract(img, "image/png")
    assert err.value.key == "extraction.needs_ocr"


def test_unsupported_type_is_refused(tmp_path):
    with pytest.raises(ExtractionError) as err:
        extract(tmp_path / "x.bin", "application/zip")
    assert err.value.key == "extraction.unsupported_type"
