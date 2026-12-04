"""Load the sample reference documents through the API, so the demo has a library to search.

The documents in `samples/reference/` are short care guides written for this project in English
and Arabic. They are simulated and say so. They go in through `POST /reference-documents` like
any upload (admin only); the worker then extracts and indexes them. Safe to run again: a file
whose name is already in the library is skipped.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
import uuid
from pathlib import Path

log = logging.getLogger("barn_docs_worker.samples")

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples" / "reference"
TIMEOUT_S = 30


class SamplesError(RuntimeError):
    """The API refused or could not be reached; the message says why."""


def _json(request: urllib.request.Request) -> object:
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        raise SamplesError(f"{request.get_method()} {request.full_url}: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SamplesError(f"{request.full_url}: {exc}") from exc


def _multipart(filename: str, data: bytes, language: str) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    dispo = "Content-Disposition: form-data"
    parts = [
        f'--{boundary}\r\n{dispo}; name="language"\r\n\r\n{language}\r\n'.encode(),
        (
            f'--{boundary}\r\n{dispo}; name="file"; filename="{filename}"\r\n'
            "Content-Type: text/plain\r\n\r\n"
        ).encode()
        + data
        + b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def sample_files(directory: Path = SAMPLES_DIR) -> list[tuple[Path, str]]:
    """(file, language) for every sample; the language is the `-en` or `-ar` before `.txt`."""
    out = []
    for path in sorted(directory.glob("*.txt")):
        language = path.stem.rsplit("-", 1)[-1]
        if language not in ("en", "ar"):
            raise ValueError(f"{path.name}: the name must end in -en or -ar")
        out.append((path, language))
    return out


def load_samples(api_base: str, username: str, password: str) -> tuple[int, int]:
    """Upload the samples that are not in the library yet. Returns (uploaded, skipped)."""
    base = api_base.rstrip("/") + "/api/v1"
    login = urllib.request.Request(
        f"{base}/auth/login",
        data=json.dumps({"username": username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    session = _json(login)
    if not isinstance(session, dict) or "token" not in session:
        raise SamplesError("login did not return a session")
    auth = {"Authorization": f"Bearer {session['token']}"}

    listing = _json(urllib.request.Request(f"{base}/reference-documents", headers=auth))
    known = {d["filename"] for d in listing} if isinstance(listing, list) else set()

    uploaded = skipped = 0
    for path, language in sample_files():
        if path.name in known:
            skipped += 1
            continue
        body, content_type = _multipart(path.name, path.read_bytes(), language)
        _json(
            urllib.request.Request(
                f"{base}/reference-documents",
                data=body,
                headers={**auth, "Content-Type": content_type},
                method="POST",
            )
        )
        uploaded += 1
        log.info("uploaded %s", path.name)
    return uploaded, skipped
