"""Split page text into search chunks. A chunk never spans two pages, so citations stay exact."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from barn_docs_worker.extract import Page

MAX_CHARS = 1000

_PARAGRAPHS = re.compile(r"\n\s*\n")
_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")


@dataclass(frozen=True)
class Chunk:
    index: int
    page: int | None
    text: str
    language: str | None
    ocr_confidence: float | None = None


def detect_language(text: str) -> str | None:
    """'ar' or 'en' by which script has more letters; None when there are no letters."""
    ar = len(_ARABIC.findall(text))
    lat = len(_LATIN.findall(text))
    if ar == 0 and lat == 0:
        return None
    return "ar" if ar > lat else "en"


def _split_long(text: str, limit: int) -> Iterator[str]:
    """Cut text longer than `limit` at the last whitespace before it (hard cut if none)."""
    while len(text) > limit:
        cut = max(text.rfind(" ", 0, limit + 1), text.rfind("\n", 0, limit + 1))
        if cut <= 0:
            cut = limit
        yield text[:cut].strip()
        text = text[cut:].strip()
    if text:
        yield text


def _pieces(text: str, limit: int) -> Iterator[str]:
    """Paragraphs packed together up to `limit` characters."""
    buf = ""
    for para in _PARAGRAPHS.split(text):
        para = para.strip()
        if not para:
            continue
        for part in _split_long(para, limit):
            if buf and len(buf) + 2 + len(part) <= limit:
                buf = f"{buf}\n\n{part}"
                continue
            if buf:
                yield buf
            buf = part
    if buf:
        yield buf


def chunk_pages(
    pages: Iterable[Page], language: str | None = None, limit: int = MAX_CHARS
) -> list[Chunk]:
    """Chunks numbered from 0 across all pages. `language` ('en'/'ar') overrides detection."""
    fixed = language if language in ("en", "ar") else None
    chunks: list[Chunk] = []
    for page in pages:
        for text in _pieces(page.text, limit):
            chunks.append(
                Chunk(
                    len(chunks), page.number, text, fixed or detect_language(text), page.confidence
                )
            )
    return chunks
