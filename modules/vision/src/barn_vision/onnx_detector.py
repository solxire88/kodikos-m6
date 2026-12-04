"""Off-the-shelf detector adapter: YOLOX (Apache-2.0) through ONNX Runtime, COCO class `cow`.

It emits detections only (`capabilities: ["detection"]`): no posture, no behaviour. The worker
gives it a frame already resized to the manifest input; the model's own input size (416 for
YOLOX-nano) is reached by letterboxing inside `predict`, and boxes are mapped back to normalised
coordinates of the frame it was given.

Model file: `<MODEL_STORE>/<file>`; its SHA-256 goes in the manifest and is checked at `load`.
Providers come from ONNX_PROVIDERS (comma list, default CPUExecutionProvider), filtered to those
the installed runtime offers.
"""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from barn_contracts.model_adapter import Context, Detection, Frame, ModelManifest, Scored

COW_CLASS = 19  # COCO, 0-based
STRIDES = (8, 16, 32)
PAD_VALUE = 114.0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def make_manifest(
    model_path: Path,
    *,
    name: str = "yolox-nano-cow",
    version: str = "0.1.0",
    width: int = 640,
    height: int = 360,
    providers: list[str] | None = None,
) -> ModelManifest:
    return {
        "manifest_version": 1,
        "name": name,
        "version": version,
        "description": "YOLOX COCO detector, cow class only (no posture or behaviour).",
        "runtime": "onnx",
        "execution_providers": providers or ["CPUExecutionProvider"],
        "artifact": {"path": model_path.name, "sha256": sha256_file(model_path)},
        "input": {"width": width, "height": height, "format": "rgb"},
        "fps": {"min": 0.5, "max": 5},
        "labels": ["cow"],
        "capabilities": ["detection"],
        "licence": "Apache-2.0",
        "training_data": "COCO 2017 (cow class)",
    }


def letterbox(img: np.ndarray, size: tuple[int, int]) -> tuple[np.ndarray, float]:
    """Resize keeping the aspect ratio into the top-left of a `size` (h, w) canvas of 114s."""
    h, w = img.shape[:2]
    scale = min(size[0] / h, size[1] / w)
    nh, nw = max(1, int(h * scale)), max(1, int(w * scale))
    ys = (np.arange(nh) / scale).astype(int).clip(0, h - 1)
    xs = (np.arange(nw) / scale).astype(int).clip(0, w - 1)
    canvas = np.full((size[0], size[1], 3), PAD_VALUE, dtype=np.float32)
    canvas[:nh, :nw] = img[ys][:, xs]  # nearest neighbour: cheap, good enough for a detector
    return canvas, scale


def decode(raw: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """YOLOX head output (N, 85) -> (N, 85) with centre-x/y and w/h in input pixels."""
    grids, strides = [], []
    for s in STRIDES:
        gh, gw = size[0] // s, size[1] // s
        xv, yv = np.meshgrid(np.arange(gw), np.arange(gh))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((gh * gw, 1), s))
    grid, stride = np.concatenate(grids), np.concatenate(strides)
    out = raw.copy()
    out[:, :2] = (raw[:, :2] + grid) * stride
    out[:, 2:4] = np.exp(raw[:, 2:4]) * stride
    return out


def nms(boxes: np.ndarray, scores: np.ndarray, iou_max: float) -> list[int]:
    """Greedy non-maximum suppression on xyxy boxes. Returns kept indices, best first."""
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy1 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx2 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy2 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        area_i = (boxes[i, 2] - boxes[i, 0]) * (boxes[i, 3] - boxes[i, 1])
        area_r = (boxes[rest, 2] - boxes[rest, 0]) * (boxes[rest, 3] - boxes[rest, 1])
        iou = inter / np.maximum(area_i + area_r - inter, 1e-9)
        order = rest[iou <= iou_max]
    return keep


def postprocess(
    raw: np.ndarray,
    size: tuple[int, int],
    scale: float,
    frame_wh: tuple[int, int],
    *,
    score_min: float = 0.3,
    iou_max: float = 0.45,
) -> list[tuple[tuple[float, float, float, float], float]]:
    """Cow boxes (normalised xyxy on the frame) with scores, from one image's raw output."""
    dec = decode(raw, size)
    scores = dec[:, 4] * dec[:, 5 + COW_CLASS]
    mask = scores >= score_min
    if not mask.any():
        return []
    dec, scores = dec[mask], scores[mask]
    xyxy = np.stack(
        (
            dec[:, 0] - dec[:, 2] / 2,
            dec[:, 1] - dec[:, 3] / 2,
            dec[:, 0] + dec[:, 2] / 2,
            dec[:, 1] + dec[:, 3] / 2,
        ),
        1,
    )
    out = []
    fw, fh = frame_wh
    for i in nms(xyxy, scores, iou_max):
        x1, y1, x2, y2 = xyxy[i] / scale
        box = (
            float(np.clip(x1 / fw, 0, 1)),
            float(np.clip(y1 / fh, 0, 1)),
            float(np.clip(x2 / fw, 0, 1)),
            float(np.clip(y2 / fh, 0, 1)),
        )
        if box[2] - box[0] > 0.005 and box[3] - box[1] > 0.005:
            out.append((box, float(scores[i])))
    return out


class OnnxCowDetector:
    manifest: ModelManifest

    def __init__(
        self, model_path: Path, *, providers: list[str] | None = None, score_min: float = 0.3
    ) -> None:
        self.path = model_path
        self.score_min = score_min
        wanted = providers or [
            p.strip()
            for p in os.environ.get("ONNX_PROVIDERS", "CPUExecutionProvider").split(",")
            if p.strip()
        ]
        self.manifest = make_manifest(model_path, providers=wanted)
        self._wanted = wanted
        self._session: Any = None
        self._size: tuple[int, int] = (416, 416)
        self._input = ""

    def load(self) -> None:
        import onnxruntime as ort

        if sha256_file(self.path) != self.manifest["artifact"]["sha256"]:
            raise RuntimeError("model file changed since the manifest was made")
        available = ort.get_available_providers()
        providers = [p for p in self._wanted if p in available] or ["CPUExecutionProvider"]
        self._session = ort.InferenceSession(str(self.path), providers=providers)
        meta = self._session.get_inputs()[0]
        self._input = meta.name
        self._size = (int(meta.shape[2]), int(meta.shape[3]))
        self.predict(
            Frame("warmup", 0, datetime.now(UTC), 64, 36, "rgb", bytes(64 * 36 * 3)),
            Context(site_id="warmup"),
        )

    def predict(self, frame: Frame, ctx: Context) -> list[Detection]:
        if self._session is None:
            raise RuntimeError("model not loaded")
        if frame.format != "rgb":
            raise ValueError(f"expected rgb, got {frame.format}")
        img = np.frombuffer(frame.data, dtype=np.uint8).reshape(frame.height, frame.width, 3)
        canvas, scale = letterbox(img[:, :, ::-1], self._size)  # YOLOX expects BGR
        blob = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32)
        raw = self._session.run(None, {self._input: blob})[0][0]
        found = postprocess(
            raw, self._size, scale, (frame.width, frame.height), score_min=self.score_min
        )
        return [
            Detection(
                bbox=box,
                cls="cow",
                det_p=min(1.0, p),
                posture=Scored("unknown", 0.0),
                behaviour=Scored("none", 0.0),
            )
            for box, p in found
        ]
