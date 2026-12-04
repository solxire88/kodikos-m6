"""Clip recorder: a ring buffer of 10 s segments per camera, cut around an alert, stream copy.

    ffmpeg -c copy -f segment  ->  <buffer>/<cam>/YYYYmmddTHHMMSSZ.ts   (kept for `keep_s`)
    alert notification         ->  wait `post_s`, concat the segments covering +-10 s with
                                   `-c copy`, hash the result, store it content-addressed
                                   (key `ab/<sha256>.mp4`) and insert a `clip` row.

The clip store is a folder (`CLIP_STORE`) or, when `CLIP_S3_ENDPOINT` is set, an S3 bucket
(SeaweedFS in the compose stack). The `clip.path` column holds the same key either way.

`barn_vision` may not read `alert`, so the alert time is the time the notification arrived and
the alert ID is the notified row ID. Later updates of the same alert are ignored (in memory).
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

log = logging.getLogger("barn_vision")

SEGMENT_S = 10
PRE_S = 10
POST_S = 10
KEEP_S = 180
STAMP = "%Y%m%dT%H%M%SZ"


def segment_start(path: Path) -> datetime | None:
    try:
        return datetime.strptime(path.stem, STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None


def covering(
    segments: list[Path], start: datetime, end: datetime, seg_s: int = SEGMENT_S
) -> list[Path]:
    """Segments that overlap [start, end], oldest first."""
    out = []
    for p in sorted(segments):
        s = segment_start(p)
        if s is not None and s <= end and s + timedelta(seconds=seg_s) >= start:
            out.append(p)
    return out


class SegmentRecorder:
    """Runs ffmpeg writing 10 s segments and prunes old ones."""

    def __init__(self, cam_id: str, url: str, buffer_dir: Path, *, keep_s: int = KEEP_S) -> None:
        self.cam_id, self.url, self.keep_s = cam_id, url, keep_s
        self.dir = buffer_dir / cam_id
        self._proc: subprocess.Popen[bytes] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def command(self, ffmpeg: str) -> list[str]:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
        if self.url.startswith("rtsp://"):
            cmd += ["-rtsp_transport", "tcp", "-timeout", "5000000"]
        else:
            cmd += ["-stream_loop", "-1", "-re"]
        cmd += [
            "-i",
            self.url,
            "-an",
            "-c",
            "copy",
            "-f",
            "segment",
            "-segment_time",
            str(SEGMENT_S),
        ]
        cmd += ["-segment_format", "mpegts", "-strftime", "1", "-reset_timestamps", "1"]
        return [*cmd, str(self.dir / f"{STAMP}.ts")]

    def start(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"seg-{self.cam_id}")
        self._thread.start()

    def _run(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            log.error("ffmpeg not found: no clips will be recorded")
            return
        delay = 1.0
        env = {"TZ": "UTC", "PATH": "/usr/bin:/bin:/usr/local/bin"}
        while not self._stop.is_set():
            self._proc = subprocess.Popen(
                self.command(ffmpeg), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            while self._proc.poll() is None and not self._stop.wait(5.0):
                self.prune()
            if self._stop.is_set():
                break
            log.warning("recorder %s: ffmpeg ended; retry in %.0f s", self.cam_id, delay)
            self._stop.wait(delay)
            delay = min(delay * 2, 30.0)

    def prune(self, now: datetime | None = None) -> int:
        cutoff = (now or datetime.now(UTC)) - timedelta(seconds=self.keep_s)
        removed = 0
        for p in self.dir.glob("*.ts"):
            s = segment_start(p)
            if s is not None and s < cutoff:
                p.unlink(missing_ok=True)
                removed += 1
        return removed

    def segments(self) -> list[Path]:
        return list(self.dir.glob("*.ts"))

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()


def cut(segments: list[Path], start: datetime, end: datetime, out: Path) -> bool:
    """Concatenate the covering segments into `out` (mp4) without re-encoding."""
    picked = covering(segments, start, end)
    ffmpeg = shutil.which("ffmpeg")
    if not picked or ffmpeg is None:
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as lst:
        lst.write("".join(f"file '{p.resolve()}'\n" for p in picked))
    try:
        run = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                lst.name,
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(out),
            ],
            capture_output=True,
            timeout=120,
            check=False,
        )
    finally:
        Path(lst.name).unlink(missing_ok=True)
    return run.returncode == 0 and out.is_file() and out.stat().st_size > 0


class ClipStore(Protocol):
    """Where finished clips live. Keys are content-addressed, so a put is idempotent."""

    def put(self, tmp: Path, key: str) -> None:
        """Take ownership of `tmp` (move or delete it) and make it readable at `key`."""
        ...


class LocalClipStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def put(self, tmp: Path, key: str) -> None:
        dest = self.root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            tmp.unlink()
        else:
            shutil.move(str(tmp), dest)


class S3ClipStore:
    """An S3 bucket (SeaweedFS, MinIO or any S3 API); created on first use if missing."""

    def __init__(self, client: Any, bucket: str) -> None:
        self.client, self.bucket = client, bucket
        self._ready = False

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> S3ClipStore | None:
        """None unless CLIP_S3_ENDPOINT is set. Credentials are required then."""
        endpoint = env.get("CLIP_S3_ENDPOINT")
        if not endpoint:
            return None
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=env["CLIP_S3_ACCESS_KEY"],
            aws_secret_access_key=env["CLIP_S3_SECRET_KEY"],
            region_name=env.get("CLIP_S3_REGION", "us-east-1"),
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3}),
        )
        return cls(client, env.get("CLIP_S3_BUCKET", "barn-clips"))

    def _ensure_bucket(self) -> None:
        if self._ready:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:  # missing (404) or not yet created: create it, let a real error raise
            self.client.create_bucket(Bucket=self.bucket)
        self._ready = True

    def put(self, tmp: Path, key: str) -> None:
        try:
            self._ensure_bucket()
            self.client.upload_file(
                str(tmp), self.bucket, key, ExtraArgs={"ContentType": "video/mp4"}
            )
        finally:
            tmp.unlink(missing_ok=True)


def as_store(store: Path | ClipStore) -> ClipStore:
    return LocalClipStore(store) if isinstance(store, Path) else store


def store_clip(tmp: Path, store: Path | ClipStore) -> tuple[str, str, int]:
    """Put `tmp` into the content-addressed store. Returns (key, sha256, size)."""
    h = hashlib.sha256()
    with tmp.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    sha = h.hexdigest()
    key = f"{sha[:2]}/{sha}.mp4"
    size = tmp.stat().st_size
    as_store(store).put(tmp, key)
    return key, sha, size


INSERT_CLIP = """
INSERT INTO clip (site_id, cam_id, start_ts, end_ts, path, sha256, size_bytes, alert_id)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""


def record_clip(
    conn: Any,
    *,
    site_id: str,
    recorder: SegmentRecorder,
    store: Path | ClipStore,
    around: datetime,
    alert_id: int | None,
    pre_s: int = PRE_S,
    post_s: int = POST_S,
) -> str | None:
    """Cut [around - pre, around + post], store it, insert the `clip` row. Returns the path."""
    start, end = around - timedelta(seconds=pre_s), around + timedelta(seconds=post_s)
    with tempfile.TemporaryDirectory(prefix="barn-clip-") as tmp_dir:
        out = Path(tmp_dir) / "clip.mp4"
        if not cut(recorder.segments(), start, end, out):
            log.warning("clip for alert %s: no footage in the buffer", alert_id)
            return None
        rel, sha, size = store_clip(out, store)
    conn.execute(INSERT_CLIP, (site_id, recorder.cam_id, start, end, rel, sha, size, alert_id))
    log.info("clip %s for alert %s (%d bytes)", rel, alert_id, size)
    return rel


class AlertClipTrigger:
    """Cut a clip on the first notification for each alert."""

    def __init__(
        self,
        *,
        site_id: str,
        conn_factory: Callable[[], Any],
        recorders: dict[str, SegmentRecorder],
        store: Path | ClipStore,
        post_s: int = POST_S,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.site_id, self._conn_factory = site_id, conn_factory
        self.recorders, self.store, self.post_s, self._sleep = recorders, store, post_s, sleep
        self._seen: dict[int, None] = {}
        self._lock = threading.Lock()

    def first_time(self, alert_id: int) -> bool:
        with self._lock:
            if alert_id in self._seen:
                return False
            self._seen[alert_id] = None
            if len(self._seen) > 5000:
                self._seen.pop(next(iter(self._seen)))
            return True

    def on_alert(self, alert_id: int, at: datetime | None = None) -> None:
        if not self.first_time(alert_id):
            return
        at = at or datetime.now(UTC)
        self._sleep(self.post_s)  # let the footage after the alert arrive
        with self._conn_factory() as conn:
            for rec in self.recorders.values():
                record_clip(
                    conn,
                    site_id=self.site_id,
                    recorder=rec,
                    store=self.store,
                    around=at,
                    alert_id=alert_id,
                    post_s=self.post_s,
                )
