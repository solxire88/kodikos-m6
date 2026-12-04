"""Camera worker: frame in, `cow.observation.v1` out, plus a no-frames watchdog.

One worker serves one camera and one model (`live` or `shadow`). It runs the model, tracks the
detections, assigns zones, validates the observation against the contract and publishes it.
It never publishes a payload that fails validation, and it never sends frames anywhere.
Health goes out on `barn/{site}/health/vision-{cam}/v1` (retained) when the status changes and
as a heartbeat every `HEARTBEAT_S`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from barn_contracts import errors
from barn_contracts.model_adapter import Context, CowModel, Frame, Zone
from barn_vision import __version__
from barn_vision.tracker import Tracker
from barn_vision.zones import zone_for_bbox

log = logging.getLogger("barn_vision")

NO_FRAMES_S = 10.0  # no frame for this long: the camera is down
HEARTBEAT_S = 30.0
DEGRADED_AFTER_ERRORS = 3  # consecutive model failures

Mode = Literal["live", "shadow"]


class Publisher(Protocol):
    def publish(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None: ...


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class CameraWorker:
    def __init__(
        self,
        *,
        site_id: str,
        cam_id: str,
        model: CowModel,
        publisher: Publisher,
        zones: tuple[Zone, ...] = (),
        mode: Mode = "live",
        started: datetime | None = None,
        perf: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.site_id, self.cam_id, self.mode = site_id, cam_id, mode
        self.model, self._pub, self.zones, self._perf = model, publisher, zones, perf
        self.tracker = Tracker()
        self.started = started or datetime.now(UTC)
        self.last_frame_ts: datetime | None = None
        self.source: str | None = None
        self.consecutive_errors = 0
        self.dropped_invalid = 0
        self._last_health: tuple[str, datetime] | None = None  # (status, when published)
        self.component = f"vision-{cam_id}"

    @property
    def obs_topic(self) -> str:
        return f"barn/{self.site_id}/cam/{self.cam_id}/obs/v1"

    @property
    def health_topic(self) -> str:
        return f"barn/{self.site_id}/health/{self.component}/v1"

    def process(self, frame: Frame, sim_truth: tuple[dict[str, Any], ...] = ()) -> dict | None:
        """Handle one frame. Returns the published observation, or None if nothing was sent."""
        self.last_frame_ts, self.source = frame.ts, frame.source
        began = self._perf()
        ctx = Context(site_id=self.site_id, zones=self.zones, sim_truth=sim_truth)
        try:
            detections = self.model.predict(frame, ctx)
        except Exception:
            self.consecutive_errors += 1
            log.exception(
                "model %s failed on frame %s", self.model.manifest["name"], frame.frame_seq
            )
            return None
        self.consecutive_errors = 0

        tracks = []
        for tracked in self.tracker.update(detections):
            d = tracked.detection
            tracks.append(
                {
                    "track_id": tracked.track_id,
                    "class": d.cls,
                    "bbox": [round(v, 4) for v in d.bbox],
                    "det_p": round(d.det_p, 3),
                    "zone": zone_for_bbox(d.bbox, self.zones),
                    "posture": {"label": d.posture.label, "p": round(d.posture.p, 3)},
                    "behaviour": {"label": d.behaviour.label, "p": round(d.behaviour.p, 3)},
                }
            )
        obs = {
            "schema": "cow.observation.v1",
            "ts": iso(frame.ts),
            "site_id": self.site_id,
            "source": frame.source,
            "cam_id": self.cam_id,
            "frame_seq": frame.frame_seq,
            "model": {
                "name": self.model.manifest["name"],
                "version": self.model.manifest["version"],
            },
            "shadow": self.mode == "shadow",
            "latency_ms": int((self._perf() - began) * 1000),
            "tracks": tracks,
        }
        problems = errors("cow.observation.v1", obs)
        if problems:
            self.dropped_invalid += 1
            log.error("observation dropped, invalid: %s", problems[0])
            return None
        self._pub.publish(self.obs_topic, obs)
        return obs

    def health(self, now: datetime) -> dict[str, Any]:
        """The component's health at `now`. Down when no frame arrived for NO_FRAMES_S."""
        since = self.last_frame_ts or self.started
        silent = (now - since).total_seconds()
        frames_down = silent > NO_FRAMES_S
        model_bad = self.consecutive_errors >= DEGRADED_AFTER_ERRORS
        frames = {
            "name": "frames",
            "status": "down" if frames_down else "ok",
            "value": round(silent, 1),
            "unit": "s",
            "since": iso(since),
        }
        if frames_down:
            frames["message_key"] = "health.vision.no_frames"
            frames["params"] = {"cam_id": self.cam_id, "seconds": int(silent)}
        model = {"name": "model", "status": "degraded" if model_bad else "ok"}
        if model_bad:
            model["message_key"] = "health.vision.model_failing"
            model["params"] = {"model": self.model.manifest["name"]}
        status = "down" if frames_down else "degraded" if model_bad else "ok"
        payload = {
            "schema": "system.health.v1",
            "ts": iso(now),
            "site_id": self.site_id,
            "component": self.component,
            "version": __version__,
            "status": status,
            "checks": [frames, model],
        }
        if self.source:  # known once a frame has arrived; sim frames make sim health
            payload["source"] = self.source
        return payload

    def tick(self, now: datetime) -> dict[str, Any] | None:
        """Publish health when it changed or the heartbeat is due. Returns what was published."""
        payload = self.health(now)
        last = self._last_health
        if last and last[0] == payload["status"] and (now - last[1]).total_seconds() < HEARTBEAT_S:
            return None
        problems = errors("system.health.v1", payload)
        if problems:  # a bug here, not bad input: say so loudly and send nothing
            log.error("health dropped, invalid: %s", problems[0])
            return None
        self._pub.publish(self.health_topic, payload, retain=True)
        self._last_health = (payload["status"], now)
        return payload
