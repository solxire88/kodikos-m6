"""The vision service: per camera a frame grabber feeding one or more scheduled models.

    grabber (ffmpeg, one per camera, at the highest scheduled fps)
        -> frame -> CameraWorker per scheduled (model, mode), every `step`-th frame
        -> observations + health -> MQTT

A model that cannot be built (no adapter, file missing, load error) is skipped with an error in
the log; the camera keeps running with the rest. A camera with no usable model is not started.
The watchdog needs `tick` about once a second: `VisionService.run` does that on the main thread.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from barn_contracts.model_adapter import CowModel
from barn_vision.config import CameraConfig
from barn_vision.grabber import FfmpegGrabber
from barn_vision.models import MOCK, ModelUnavailable, create_model
from barn_vision.mqtt import TruthCache
from barn_vision.worker import CameraWorker, Publisher

log = logging.getLogger("barn_vision")

# The process itself reports `ok` this often; the MQTT last-will reports `down` if it dies.
SERVICE_HEARTBEAT_S = 30.0

ModelFactory = Callable[..., CowModel]
GrabberFactory = Callable[..., Any]


class CameraRun:
    def __init__(self, cam: CameraConfig, grabber: Any, workers: list[tuple[CameraWorker, int]]):
        self.cam, self.grabber, self.workers = cam, grabber, workers
        self.thread: threading.Thread | None = None

    @property
    def live(self) -> CameraWorker:
        return next((w for w, _ in self.workers if w.mode == "live"), self.workers[0][0])


class VisionService:
    def __init__(
        self,
        *,
        site_id: str,
        cameras: list[CameraConfig],
        publisher: Publisher,
        go2rtc: str = "rtsp://localhost:8554",
        model_store: Path | None = None,
        truth: TruthCache | None = None,
        make_model: ModelFactory = create_model,
        make_grabber: GrabberFactory = FfmpegGrabber,
    ) -> None:
        self.site_id, self.cameras, self._pub = site_id, cameras, publisher
        self.go2rtc, self.model_store = go2rtc, model_store
        self.truth = truth or TruthCache()
        self._make_model, self._make_grabber = make_model, make_grabber
        self.runs: list[CameraRun] = []
        self._stop = threading.Event()
        self._last_beat: datetime | None = None

    def build(self) -> None:
        for cam in self.cameras:
            run = self._build_camera(cam)
            if run is None:
                log.error("camera %s: no usable model, not started", cam.cam_id)
                continue
            self.runs.append(run)

    def _build_camera(self, cam: CameraConfig) -> CameraRun | None:
        built: list[tuple[CowModel, float, str]] = []
        for s in cam.schedule:
            try:
                model = self._make_model(s.model_name, s.model_version, store=self.model_store)
            except ModelUnavailable as err:
                log.error("camera %s: model skipped: %s", cam.cam_id, err)
                continue
            built.append((model, s.fps, s.mode))
        if not built:
            return None
        live = next((b for b in built if b[2] == "live"), built[0])
        size = (live[0].manifest["input"]["width"], live[0].manifest["input"]["height"])
        top_fps = max(fps for _, fps, _ in built)
        workers: list[tuple[CameraWorker, int]] = []
        for model, fps, mode in built:
            m_size = (model.manifest["input"]["width"], model.manifest["input"]["height"])
            if m_size != size:
                log.error(
                    "camera %s: %s needs input %s, stream is %s: skipped",
                    cam.cam_id,
                    model.manifest["name"],
                    m_size,
                    size,
                )
                continue
            worker = CameraWorker(
                site_id=self.site_id,
                cam_id=cam.cam_id,
                model=model,
                publisher=self._pub,
                zones=cam.zones,
                mode=mode,  # type: ignore[arg-type]
            )
            workers.append((worker, max(1, round(top_fps / fps))))
        grabber = self._make_grabber(
            cam_id=cam.cam_id,
            url=cam.stream_url(self.go2rtc),
            fps=top_fps,
            width=size[0],
            height=size[1],
            loop=cam.loop,
            source="sim" if any(m.manifest["runtime"] == "mock" for m, _, _ in built) else "real",
        )
        return CameraRun(cam, grabber, workers)

    def _camera_loop(self, run: CameraRun) -> None:
        wants_truth = any(w.model.manifest["runtime"] == "mock" for w, _ in run.workers)
        try:
            for frame in run.grabber.frames():
                snap = self.truth.snapshot(time.monotonic()) if wants_truth else ()
                for worker, step in run.workers:
                    if frame.frame_seq % step == 0:
                        worker.process(frame, snap)
                if self._stop.is_set():
                    break
        except Exception:
            log.exception("camera %s: frame loop crashed", run.cam.cam_id)

    def start(self) -> None:
        for run in self.runs:
            run.thread = threading.Thread(
                target=self._camera_loop, args=(run,), daemon=True, name=f"cam-{run.cam.cam_id}"
            )
            run.thread.start()

    def tick(self, now: datetime | None = None) -> None:
        now = now or datetime.now(UTC)
        self._heartbeat(now)
        for run in self.runs:
            run.live.tick(now)

    @property
    def health_topic(self) -> str:
        return f"barn/{self.site_id}/health/vision/v1"

    def _heartbeat(self, now: datetime) -> None:
        """Say the vision process is alive (retained), so a stale `down` from a restart clears."""
        if self._last_beat and (now - self._last_beat).total_seconds() < SERVICE_HEARTBEAT_S:
            return
        self._last_beat = now
        self._pub.publish(
            self.health_topic,
            {
                "schema": "system.health.v1",
                "ts": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "site_id": self.site_id,
                "source": "real",
                "component": "vision",
                "status": "ok",
            },
            retain=True,
        )

    def run(self, stop: threading.Event) -> None:
        self.build()
        if not self.runs:
            raise RuntimeError("no camera could be started")
        self.start()
        try:
            while not stop.wait(1.0):
                self.tick()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self._stop.set()
        for run in self.runs:
            run.grabber.stop()
        for run in self.runs:
            if run.thread is not None:
                run.thread.join(timeout=5.0)


def uses_mock(cameras: list[CameraConfig]) -> bool:
    return any(s.model_name == MOCK for c in cameras for s in c.schedule)
