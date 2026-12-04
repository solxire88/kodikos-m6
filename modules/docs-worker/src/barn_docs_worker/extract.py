"""Text extraction from stored files. Extracted text is untrusted: it is stored, never run.

Failures raise `ExtractionError` with a message key (stored in `cow_document.extraction_error`),
never English text.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

PDF = "application/pdf"
TEXT = "text/plain"
IMAGES = ("image/jpeg", "image/png", "image/webp")
SUPPORTED = (PDF, TEXT, *IMAGES)

OCR_TIMEOUT_S = 120  # per page or image
OCR_DPI = 200
MAX_OCR_PAGES = 50  # a longer scan fails with extraction.too_long instead of hogging the worker

PDFTOTEXT_TIMEOUT_S = 60

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t ]+")
_BLANK_LINES = re.compile(r"\n{3,}")


class ExtractionError(Exception):
    """Extraction failed; `key` is a message key."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class Page:
    number: int | None  # 1-based PDF page; None for plain text
    text: str
    confidence: float | None = None  # OCR only: mean word confidence, 0 to 1


def clean(text: str) -> str:
    """Drop control characters (Postgres rejects NUL), squeeze spaces and blank lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def resolve(root: Path, rel: str) -> Path | None:
    """Absolute path of a stored file, or None if it escapes the store or is missing."""
    base = root.resolve()
    path = (base / rel).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        return None
    return path


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pdftotext_bin() -> str | None:
    return os.environ.get("PDFTOTEXT") or shutil.which("pdftotext")


def pdf_pages(path: Path) -> list[Page]:
    """One Page per PDF page (pdftotext separates pages with form feeds)."""
    exe = pdftotext_bin()
    if not exe:
        raise ExtractionError("extraction.tool_missing")
    try:
        out = subprocess.run(
            [exe, "-enc", "UTF-8", "-eol", "unix", str(path), "-"],
            capture_output=True,
            timeout=PDFTOTEXT_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise ExtractionError("extraction.timeout") from err
    if out.returncode != 0:
        raise ExtractionError("extraction.pdf_unreadable")
    raw = out.stdout.decode("utf-8", errors="replace").split("\f")
    if raw and not raw[-1].strip():
        raw.pop()  # pdftotext ends every page, the last one too, with a form feed
    return [Page(i, clean(t)) for i, t in enumerate(raw, start=1)]


def tesseract_bin() -> str | None:
    return os.environ.get("TESSERACT") or shutil.which("tesseract")


def ocr_enabled() -> bool:
    return os.environ.get("OCR", "on").lower() not in ("off", "0", "false")


def ocr_langs() -> str:
    return os.environ.get("TESSERACT_LANGS", "ara+eng")


def parse_tsv(tsv: str) -> tuple[str, float | None]:
    """Text (lines and paragraphs kept) and mean word confidence (0 to 1) from tesseract TSV."""
    lines: dict[tuple[int, int, int], list[str]] = {}
    confs: list[float] = []
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        word = cols[11].strip()
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if not word or conf < 0:
            continue
        lines.setdefault((int(cols[2]), int(cols[3]), int(cols[4])), []).append(word)
        confs.append(conf)
    out: list[str] = []
    previous: tuple[int, int] | None = None
    for (block, par, _), words in lines.items():
        if previous is not None and previous != (block, par):
            out.append("")
        out.append(" ".join(words))
        previous = (block, par)
    confidence = round(sum(confs) / len(confs) / 100, 3) if confs else None
    return clean("\n".join(out)), confidence


def ocr_image(path: Path, number: int | None = None) -> Page:
    """Run Tesseract on one image. Raises ExtractionError (tool, language, timeout, failure)."""
    exe = tesseract_bin()
    if not exe:
        raise ExtractionError("extraction.tool_missing")
    try:
        out = subprocess.run(
            [exe, str(path), "stdout", "-l", ocr_langs(), "tsv"],
            capture_output=True,
            timeout=OCR_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise ExtractionError("extraction.timeout") from err
    if out.returncode != 0:
        err_text = out.stderr.decode("utf-8", errors="replace")
        if "Failed loading language" in err_text or "Error opening data file" in err_text:
            raise ExtractionError("extraction.ocr_language_missing")
        raise ExtractionError("extraction.ocr_failed")
    text, confidence = parse_tsv(out.stdout.decode("utf-8", errors="replace"))
    return Page(number, text, confidence)


def ocr_pdf(path: Path) -> list[Page]:
    """Render each page with pdftoppm and OCR it. For scans with no text layer."""
    exe = shutil.which("pdftoppm") or os.environ.get("PDFTOPPM")
    if not exe:
        raise ExtractionError("extraction.tool_missing")
    with tempfile.TemporaryDirectory(prefix="barn-ocr-") as tmp:
        try:
            run = subprocess.run(
                [
                    exe,
                    "-r",
                    str(OCR_DPI),
                    "-l",
                    str(MAX_OCR_PAGES + 1),
                    "-png",
                    str(path),
                    str(Path(tmp) / "p"),
                ],
                capture_output=True,
                timeout=PDFTOTEXT_TIMEOUT_S * 3,
                check=False,
            )
        except subprocess.TimeoutExpired as err:
            raise ExtractionError("extraction.timeout") from err
        if run.returncode != 0:
            raise ExtractionError("extraction.pdf_unreadable")
        images = sorted(Path(tmp).glob("p-*.png"))
        if len(images) > MAX_OCR_PAGES:
            raise ExtractionError("extraction.too_long")
        return [ocr_image(img, i) for i, img in enumerate(images, start=1)]


def text_pages(path: Path) -> list[Page]:
    return [Page(None, clean(path.read_bytes().decode("utf-8-sig", errors="replace")))]


def extract(path: Path, mime_type: str) -> list[Page]:
    """Pages with text. Raises ExtractionError; `extraction.needs_ocr` when there is none."""
    if mime_type == PDF:
        pages = [p for p in pdf_pages(path) if p.text]
        if not pages and ocr_enabled():
            pages = ocr_pdf(path)  # a scan: no text layer
    elif mime_type in IMAGES:
        if not ocr_enabled():
            raise ExtractionError("extraction.needs_ocr")
        pages = [ocr_image(path)]
    elif mime_type == TEXT:
        pages = text_pages(path)
    else:
        raise ExtractionError("extraction.unsupported_type")
    pages = [p for p in pages if p.text]
    if not pages:
        if mime_type in (PDF, *IMAGES) and not ocr_enabled():
            raise ExtractionError("extraction.needs_ocr")
        raise ExtractionError("extraction.empty")
    return pages
