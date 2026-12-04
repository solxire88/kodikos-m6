"""Content-addressed document storage (SHA-256) and type checks by file content.

The client's declared content type is never trusted: the type is read from the bytes.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

MAX_DOCUMENT_BYTES = 25 * 1024 * 1024  # matches cow_document.size_bytes and the contract
_UNSAFE_FILENAME_CHARS = re.compile(r"[\x00-\x1f\x7f/\\]")


def sniff_mime(data: bytes) -> str | None:
    """Return an allowed MIME type for these bytes, or None if the type is not allowed."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if b"\x00" not in data:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        return "text/plain"
    return None


def safe_filename(name: str | None) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = _UNSAFE_FILENAME_CHARS.sub("", base).strip().lstrip(".")
    return base[:255] or "upload"


def storage_path_for(sha256: str) -> str:
    return f"{sha256[:2]}/{sha256[2:4]}/{sha256}"


def store(root: Path, data: bytes) -> tuple[str, str]:
    """Write the bytes once under their hash. Return (sha256, path relative to root)."""
    sha = hashlib.sha256(data).hexdigest()
    rel = storage_path_for(sha)
    target = root / rel
    if target.exists():
        return sha, rel
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".upload-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return sha, rel


def resolve(root: Path, rel: str) -> Path | None:
    """Absolute path of a stored file, or None if it escapes the store or is missing."""
    base = root.resolve()
    path = (base / rel).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        return None
    return path
