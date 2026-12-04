"""Reading clip bytes back from where vision stored them (a folder or an S3 bucket).

Vision writes `clip.path` as a content-addressed key (`ab/<sha256>.mp4`). The API only reads,
and only keys of that shape, so a bad row can never point outside the store.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from barn_api.settings import Settings

KEY = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{64}\.mp4$")
CHUNK = 1 << 20


class ClipMissing(Exception):
    """The row exists but the bytes are not in the store."""


@dataclass
class ClipBody:
    chunks: Iterator[bytes]
    size: int  # bytes in this body
    total: int  # bytes in the whole clip
    start: int  # first byte of this body


def parse_range(header: str | None, total: int) -> tuple[int, int] | None:
    """`bytes=a-b`, `bytes=a-`, `bytes=-n` -> (first, last) inclusive. None: send everything."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    first, _, last = header[6:].partition("-")
    try:
        if first == "":
            n = int(last)
            if n <= 0:
                return None
            return max(total - n, 0), total - 1
        a = int(first)
        b = int(last) if last else total - 1
    except ValueError:
        return None
    if a >= total or b < a:
        return None
    return a, min(b, total - 1)


def _s3_client(settings: Settings) -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=settings.clip_s3_endpoint,
        aws_access_key_id=settings.clip_s3_access_key,
        aws_secret_access_key=settings.clip_s3_secret_key,
        region_name="us-east-1",
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 2}),
    )


def open_clip(
    settings: Settings, key: str, range_header: str | None = None, *, s3_client: Any = None
) -> ClipBody:
    if not KEY.match(key):
        raise ClipMissing(key)
    if settings.clip_s3_endpoint:
        client = s3_client or _s3_client(settings)
        try:
            head = client.head_object(Bucket=settings.clip_s3_bucket, Key=key)
        except Exception as err:  # not found, or the store is down: either way, no bytes
            raise ClipMissing(key) from err
        total = int(head["ContentLength"])
        rng = parse_range(range_header, total)
        args: dict[str, Any] = {"Bucket": settings.clip_s3_bucket, "Key": key}
        if rng:
            args["Range"] = f"bytes={rng[0]}-{rng[1]}"
        body = client.get_object(**args)["Body"]
        first, last = rng or (0, total - 1)
        return ClipBody(body.iter_chunks(CHUNK), last - first + 1, total, first)
    path = settings.clip_store / key
    if not path.is_file():
        raise ClipMissing(key)
    total = path.stat().st_size
    first, last = parse_range(range_header, total) or (0, total - 1)

    def read() -> Iterator[bytes]:
        with path.open("rb") as fh:
            fh.seek(first)
            left = last - first + 1
            while left > 0:
                block = fh.read(min(CHUNK, left))
                if not block:
                    break
                left -= len(block)
                yield block

    return ClipBody(read(), last - first + 1, total, first)
