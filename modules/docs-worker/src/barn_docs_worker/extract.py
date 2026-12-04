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
from dataclasses import dataclass
from pathlib import Path

PDF = "application/pdf"
TEXT = "text/plain"
SUPPORTED = (PDF, TEXT)  # images wait for OCR (Should): they stay pending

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


def text_pages(path: Path) -> list[Page]:
    return [Page(None, clean(path.read_bytes().decode("utf-8-sig", errors="replace")))]


def extract(path: Path, mime_type: str) -> list[Page]:
    """Pages with text. Raises ExtractionError; `extraction.needs_ocr` when there is none."""
    if mime_type == PDF:
        pages = pdf_pages(path)
    elif mime_type == TEXT:
        pages = text_pages(path)
    else:
        raise ExtractionError("extraction.unsupported_type")
    pages = [p for p in pages if p.text]
    if not pages:
        raise ExtractionError("extraction.needs_ocr" if mime_type == PDF else "extraction.empty")
    return pages
