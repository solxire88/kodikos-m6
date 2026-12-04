"""Mock CowModel: reads simulator ground truth and behaves like an imperfect real model.

It turns `sim.truth.v1` position messages for the camera into detections, then degrades them:
about 10 % of the cows are missed, confidences flicker, boxes jitter, and now and then a box
jumps far enough that the worker's tracker starts a new track (an ID switch, since a model
cannot keep IDs itself). A random generator with a seed makes runs repeatable.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable

from barn_contracts.model_adapter import (
    Context,
    Detection,
    Frame,
    ModelManifest,
    Scored,
)

MANIFEST: ModelManifest = {
    "manifest_version": 1,
    "name": "mock-cow-behaviour",
    "version": "0.1.0",
    "description": "Simulator truth with misses, flicker, jitter and ID switches (no video).",
    "runtime": "mock",
    "input": {"width": 640, "height": 360, "format": "rgb"},
    "fps": {"min": 1, "max": 5},
    "labels": ["cow"],
    "capabilities": [
        "detection",
        "posture",
        "behaviour.eating",
        "behaviour.drinking",
        "behaviour.walking",
        "behaviour.mounting",
    ],
    "licence": "Apache-2.0",
    "training_data": "none: reads simulator truth (source: sim)",
}


def _clamp(v: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, v))


class MockCowModel:
    manifest: ModelManifest = MANIFEST

    def __init__(
        self,
        *,
        seed: int = 0,
        miss_rate: float = 0.10,
        id_switch_rate: float = 0.02,
        jitter: float = 0.01,
        latency_s: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._rng = random.Random(seed)
        self.miss_rate, self.id_switch_rate = miss_rate, id_switch_rate
        self.jitter, self.latency_s, self._sleep = jitter, latency_s, sleep
        self.loaded = False

    def load(self) -> None:
        self.loaded = True

    def predict(self, frame: Frame, ctx: Context) -> list[Detection]:
        if not self.loaded:
            raise RuntimeError("model not loaded")
        if self.latency_s:
            self._sleep(self.latency_s * self._rng.uniform(0.5, 1.5))
        detections: list[Detection] = []
        for truth in ctx.sim_truth:
            pos = truth.get("position") or {}
            if truth.get("kind") != "position" or pos.get("cam_id") not in (None, frame.cam_id):
                continue
            if "bbox" not in pos or self._rng.random() < self.miss_rate:
                continue
            detections.append(self._detect(pos))
        return detections

    def _detect(self, pos: dict) -> Detection:
        rng = self._rng
        x1, y1, x2, y2 = pos["bbox"]
        dx, dy = (rng.uniform(-self.jitter, self.jitter) for _ in range(2))
        if rng.random() < self.id_switch_rate:
            dx += rng.choice((-1, 1)) * 0.25  # far enough to lose the track
        w, h = x2 - x1, y2 - y1
        nx1 = _clamp(x1 + dx, 0.0, 1.0 - w)
        ny1 = _clamp(y1 + dy, 0.0, 1.0 - h)
        posture = pos.get("posture")
        behaviour = pos.get("behaviour", "none")
        return Detection(
            bbox=(nx1, ny1, nx1 + w, ny1 + h),
            cls="cow",
            det_p=_clamp(rng.uniform(0.75, 0.98)),
            posture=Scored(posture, _clamp(rng.uniform(0.7, 0.97)))
            if posture
            else Scored("unknown", 0.0),
            behaviour=Scored(behaviour, _clamp(rng.uniform(0.6, 0.95))),
        )
