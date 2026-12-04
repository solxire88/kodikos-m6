"""Command line. `demo` runs the mock model over a scripted barn and prints the messages.

No broker, video or database is needed: truth positions come from the built-in scenario and
every message goes to stdout as one JSON line (`topic` + `payload`). `--cam-dead-after N` stops
the frames after N so the watchdog's `down` health message can be seen.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from barn_contracts.model_adapter import Frame, Zone
from barn_vision import __version__, clips, config
from barn_vision.mock_model import MockCowModel
from barn_vision.mqtt import MqttLink, TruthCache
from barn_vision.runner import VisionService, uses_mock
from barn_vision.worker import NO_FRAMES_S, CameraWorker

log = logging.getLogger("barn_vision")

DEMO_ZONES = (
    Zone("feed_alley", ((0.0, 0.0), (1.0, 0.0), (1.0, 0.4), (0.0, 0.4))),
    Zone("lying_area", ((0.0, 0.4), (1.0, 0.4), (1.0, 1.0), (0.0, 1.0))),
)


class PrintPublisher:
    def publish(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None:
        print(json.dumps({"topic": topic, "retain": retain, "payload": payload}))


def demo_truth(frame_seq: int) -> tuple[dict[str, Any], ...]:
    """Two cows: one eating at the feed rail, one lying in the lying area (source: sim)."""

    def position(cow_id: str, bbox: list[float], zone: str, posture: str, behaviour: str) -> dict:
        return {
            "kind": "position",
            "cow_id": cow_id,
            "position": {
                "zone": zone,
                "cam_id": "cam1",
                "bbox": bbox,
                "posture": posture,
                "behaviour": behaviour,
            },
        }

    return (
        position("4102", [0.30, 0.10, 0.45, 0.35], "feed_alley", "standing", "eating"),
        position("4127", [0.55, 0.55, 0.80, 0.75], "lying_area", "lying", "none"),
    )


def run_demo(frames: int, fps: float, seed: int, cam_dead_after: int | None) -> None:
    start = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    worker = CameraWorker(
        site_id="site-dev",
        cam_id="cam1",
        model=MockCowModel(seed=seed),
        publisher=PrintPublisher(),
        zones=DEMO_ZONES,
        started=start,
    )
    worker.model.load()
    for i in range(frames):
        now = start + timedelta(seconds=i / fps)
        if cam_dead_after is None or i < cam_dead_after:
            worker.process(Frame("cam1", i, now, 640, 360, "rgb", b"", source="sim"), demo_truth(i))
        worker.tick(now)
    if cam_dead_after is not None:  # keep ticking until the watchdog notices
        now = start + timedelta(seconds=frames / fps + NO_FRAMES_S + 1)
        worker.tick(now)


def _listen_alerts(
    trigger: clips.AlertClipTrigger, database_url: str, stop: threading.Event
) -> None:
    """LISTEN alert_changed; each new alert gets a clip (cut in its own thread: it waits)."""
    while not stop.is_set():
        try:
            with psycopg.connect(database_url, autocommit=True) as conn:
                conn.execute("LISTEN alert_changed")
                while not stop.is_set():
                    for note in conn.notifies(timeout=2.0, stop_after=1):
                        if note.payload.isdigit():
                            threading.Thread(
                                target=trigger.on_alert, args=(int(note.payload),), daemon=True
                            ).start()
        except psycopg.OperationalError as err:
            log.warning("alert listener: database unavailable (%s)", err)
            stop.wait(5.0)


def run_service(no_clips: bool) -> int:
    site_id = os.environ.get("SITE_ID", "site-dev")
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        with psycopg.connect(database_url, autocommit=True) as conn:
            cameras = config.load_from_db(conn, site_id)
    else:
        cameras = config.from_env()
    if not cameras:
        log.error("no cameras: set DATABASE_URL (cfg_v_camera_zone) or CAMERA_URL")
        return 2
    link = MqttLink(
        host=os.environ.get("MQTT_HOST", "localhost"),
        port=int(os.environ.get("MQTT_PORT", "1883")),
        client_id=f"vision-{site_id}",
        username=os.environ.get("MQTT_USERNAME", ""),
        password=os.environ.get("MQTT_PASSWORD", ""),
        will=(
            f"barn/{site_id}/health/vision/v1",
            {
                "schema": "system.health.v1",
                "ts": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "site_id": site_id,
                "source": "real",
                "component": "vision",
                "status": "down",
            },
        ),
    )
    truth = TruthCache()
    if uses_mock(cameras):
        link.subscribe(f"barn/{site_id}/sim/truth/v1", lambda p: truth.update(p, time.monotonic()))
    go2rtc = os.environ.get("GO2RTC_RTSP", "rtsp://localhost:8554")
    service = VisionService(
        site_id=site_id,
        cameras=cameras,
        publisher=link,
        go2rtc=go2rtc,
        model_store=Path(os.environ.get("MODEL_STORE", "./storage/models")),
        truth=truth,
    )
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    recorders: dict[str, clips.SegmentRecorder] = {}
    if not no_clips:
        buffer_dir = Path(os.environ.get("CLIP_BUFFER", "./storage/clip-buffer"))
        for cam in cameras:
            rec = clips.SegmentRecorder(cam.cam_id, cam.stream_url(go2rtc), buffer_dir)
            rec.start()
            recorders[cam.cam_id] = rec
        if database_url and recorders:
            trigger = clips.AlertClipTrigger(
                site_id=site_id,
                conn_factory=lambda: psycopg.connect(database_url, autocommit=True),
                recorders=recorders,
                store=clips.S3ClipStore.from_env(os.environ)
                or Path(os.environ.get("CLIP_STORE", "./storage/clips")),
            )
            threading.Thread(
                target=_listen_alerts, args=(trigger, database_url, stop), daemon=True
            ).start()
    link.start()
    try:
        service.run(stop)
    except RuntimeError as err:
        log.error("%s", err)
        return 2
    finally:
        for rec in recorders.values():
            rec.stop()
        link.stop()
    return 0


def make_test_video(out: Path, seconds: int, size: str) -> int:
    """A synthetic video (ffmpeg test pattern) to use as a fake camera: CAMERA_URL=<file>."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size={size}:rate=10",
        "-t",
        str(seconds),
        "-pix_fmt",
        "yuv420p",
        str(out),
    ]
    return subprocess.run(cmd, check=False).returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-vision")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("demo", help="mock model over a scripted barn, messages to stdout")
    p.add_argument("--frames", type=int, default=10)
    p.add_argument("--fps", type=float, default=2.0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--cam-dead-after", type=int, help="stop frames after this many")
    p = sub.add_parser("run", help="grab frames, run the scheduled models, publish over MQTT")
    p.add_argument("--no-clips", action="store_true", help="do not record or cut clips")
    p = sub.add_parser("fake-video", help="write a synthetic test video to use as a fake camera")
    p.add_argument("out", type=Path)
    p.add_argument("--seconds", type=int, default=20)
    p.add_argument("--size", default="640x360")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.command == "demo":
        run_demo(args.frames, args.fps, args.seed, args.cam_dead_after)
        return 0
    if args.command == "run":
        return run_service(args.no_clips)
    if args.command == "fake-video":
        return make_test_video(args.out, args.seconds, args.size)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
