"""Two-stage YOLO11 adapter: find cows, then say what each one is doing.

Stage 1, a YOLO11n detector (one class, `Cow`), gives the boxes. Stage 2, a YOLO11n-cls
classifier, looks at the crop of each box and returns one of six labels: drinking, eating,
lying, mounting, standing, walking. The adapter maps them onto the CowModel contract:

    lying                              -> posture lying, behaviour none
    standing                           -> posture standing, behaviour none
    eating, drinking, walking, mounting -> behaviour <label>, posture standing (they happen
                                          upright; the classifier does not say so, it is our call)
    top probability below CLS_MIN      -> posture unknown, behaviour none

Both files are ONNX exports of Ultralytics weights (AGPL-3.0, see the manifest licence). The
detector is the manifest artifact; the classifier is listed under `companion_artifacts` and its
SHA-256 is checked at `load` too. Pre- and post-processing are plain numpy, as in
`onnx_detector.py`, so the image needs only onnxruntime.

Preprocessing follows Ultralytics: the detector gets the frame letterboxed (centred, grey 114)
to its input size, RGB, scaled 0..1; the classifier gets the crop with its shorter side resized
to 224, centre-cropped to 224 x 224, RGB, scaled 0..1 (mean 0, std 1).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from barn_contracts.model_adapter import (
    BehaviourLabel,
    Context,
    Detection,
    Frame,
    ModelManifest,
    PostureLabel,
    Scored,
)
from barn_vision.onnx_detector import nms, sha256_file

NAME = "yolo11n-cow-behaviour"
VERSION = "0.2.0"
DET_FILE = "cow_detector_yolo11n.onnx"
CLS_FILE = "cow_behaviour_yolo11n-cls.onnx"
CLASSES = ("drinking", "eating", "lying", "mounting", "standing", "walking")  # training order
BEHAVIOURS: tuple[BehaviourLabel, ...] = ("eating", "drinking", "walking", "mounting")
PAD = 114.0
CLS_SIZE = 224
MAX_CROPS = 32  # the best-scored cows per frame: bounds the cost of stage 2


def make_manifest(
    det_path: Path, cls_path: Path, *, providers: list[str] | None = None
) -> ModelManifest:
    return {
        "manifest_version": 1,
        "name": NAME,
        "version": VERSION,
        "description": (
            "YOLO11n cow detector plus YOLO11n-cls behaviour classifier (drinking, eating, "
            "lying, mounting, standing, walking). Research weights: the detector reached "
            "mAP50 0.61 on its own validation set, the classifier top-1 accuracy 0.875."
        ),
        "runtime": "onnx",
        "execution_providers": providers or ["CPUExecutionProvider"],
        "artifact": {"path": det_path.name, "sha256": sha256_file(det_path)},
        "companion_artifacts": [{"path": cls_path.name, "sha256": sha256_file(cls_path)}],
        "input": {"width": 640, "height": 360, "format": "rgb"},
        "fps": {"min": 0.5, "max": 5},
        "labels": ["cow"],
        "capabilities": [
            "detection",
            "posture",
            "behaviour.eating",
            "behaviour.drinking",
            "behaviour.walking",
            "behaviour.mounting",
        ],
        "licence": "AGPL-3.0-only",
        "training_data": (
            "Detector: 'cattle-cow-dataset' (150 epochs). Classifier: 'behaviour_cls' (6 classes). "
            "Trained with Ultralytics 8.4.227; dataset licences not verified."
        ),
    }


def resize_bilinear(img: np.ndarray, height: int, width: int) -> np.ndarray:
    """Bilinear resize of an (h, w, 3) array to (height, width, 3), float32."""
    h, w = img.shape[:2]
    if (h, w) == (height, width):
        return img.astype(np.float32)
    ys = np.clip((np.arange(height) + 0.5) * h / height - 0.5, 0, h - 1)
    xs = np.clip((np.arange(width) + 0.5) * w / width - 0.5, 0, w - 1)
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    y1, x1 = np.minimum(y0 + 1, h - 1), np.minimum(x0 + 1, w - 1)
    wy, wx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    src = img.astype(np.float32)
    top = src[y0][:, x0] * (1 - wx) + src[y0][:, x1] * wx
    bottom = src[y1][:, x0] * (1 - wx) + src[y1][:, x1] * wx
    return top * (1 - wy) + bottom * wy


def letterbox_centered(
    img: np.ndarray, size: tuple[int, int]
) -> tuple[np.ndarray, float, tuple[float, float]]:
    """Fit into a `size` (h, w) canvas of 114s, centred. Returns canvas, scale, (pad_x, pad_y)."""
    h, w = img.shape[:2]
    scale = min(size[0] / h, size[1] / w)
    nh, nw = max(1, round(h * scale)), max(1, round(w * scale))
    top, left = (size[0] - nh) // 2, (size[1] - nw) // 2
    canvas = np.full((size[0], size[1], 3), PAD, dtype=np.float32)
    canvas[top : top + nh, left : left + nw] = resize_bilinear(img, nh, nw)
    return canvas, scale, (float(left), float(top))


def decode_detections(
    raw: np.ndarray,
    scale: float,
    pad: tuple[float, float],
    frame_wh: tuple[int, int],
    *,
    score_min: float,
    iou_max: float,
) -> list[tuple[tuple[float, float, float, float], float]]:
    """YOLO11 head output (5, N) = cx, cy, w, h, score in input pixels -> normalised boxes."""
    rows = raw.T  # (N, 5)
    scores = rows[:, 4]
    keep = scores >= score_min
    if not keep.any():
        return []
    rows, scores = rows[keep], scores[keep]
    xyxy = np.stack(
        (
            rows[:, 0] - rows[:, 2] / 2,
            rows[:, 1] - rows[:, 3] / 2,
            rows[:, 0] + rows[:, 2] / 2,
            rows[:, 1] + rows[:, 3] / 2,
        ),
        1,
    )
    fw, fh = frame_wh
    out = []
    for i in nms(xyxy, scores, iou_max):
        x1, y1, x2, y2 = xyxy[i]
        box = (
            float(np.clip((x1 - pad[0]) / scale / fw, 0, 1)),
            float(np.clip((y1 - pad[1]) / scale / fh, 0, 1)),
            float(np.clip((x2 - pad[0]) / scale / fw, 0, 1)),
            float(np.clip((y2 - pad[1]) / scale / fh, 0, 1)),
        )
        if box[2] - box[0] > 0.005 and box[3] - box[1] > 0.005:
            out.append((box, float(scores[i])))
    return out


def classifier_input(crop: np.ndarray) -> np.ndarray:
    """Crop (h, w, 3 rgb) -> (1, 3, 224, 224) float32: shorter side to 224, centre crop, 0..1."""
    h, w = crop.shape[:2]
    scale = CLS_SIZE / min(h, w)
    nh, nw = max(CLS_SIZE, round(h * scale)), max(CLS_SIZE, round(w * scale))
    img = resize_bilinear(crop, nh, nw)
    top, left = (nh - CLS_SIZE) // 2, (nw - CLS_SIZE) // 2
    img = img[top : top + CLS_SIZE, left : left + CLS_SIZE] / 255.0
    return np.ascontiguousarray(img.transpose(2, 0, 1)[None], dtype=np.float32)


def probabilities(out: np.ndarray) -> np.ndarray:
    """Class probabilities from the classifier output.

    An Ultralytics classifier exported to ONNX already ends in a softmax; a raw-logit export
    would not. Accept either: a vector of non-negative values summing to 1 is used as is.
    """
    out = out.astype(np.float64)
    if (out >= 0).all() and abs(out.sum() - 1.0) < 1e-3:
        return out
    e = np.exp(out - out.max())
    return e / e.sum()


def to_signals(
    probs: np.ndarray, *, cls_min: float
) -> tuple[Scored[PostureLabel], Scored[BehaviourLabel]]:
    """The contract's posture and behaviour from the classifier's six probabilities."""
    i = int(probs.argmax())
    label, p = CLASSES[i], float(probs[i])
    if p < cls_min:
        return Scored("unknown", 0.0), Scored("none", 0.0)
    if label == "lying":
        return Scored("lying", p), Scored("none", p)
    if label == "standing":
        return Scored("standing", p), Scored("none", p)
    behaviour: BehaviourLabel = label  # type: ignore[assignment]
    return Scored("standing", p), Scored(behaviour, p)


class OnnxYoloCowModel:
    manifest: ModelManifest

    def __init__(
        self,
        det_path: Path,
        cls_path: Path,
        *,
        providers: list[str] | None = None,
        score_min: float = 0.5,
        iou_max: float = 0.7,
        cls_min: float = 0.5,
    ) -> None:
        self.det_path, self.cls_path = det_path, cls_path
        self.score_min, self.iou_max, self.cls_min = score_min, iou_max, cls_min
        self._wanted = providers or [
            p.strip()
            for p in os.environ.get("ONNX_PROVIDERS", "CPUExecutionProvider").split(",")
            if p.strip()
        ]
        self.manifest = make_manifest(det_path, cls_path, providers=self._wanted)
        self._det: Any = None
        self._cls: Any = None
        self._det_size: tuple[int, int] = (640, 640)

    def load(self) -> None:
        import onnxruntime as ort

        for path, want in (
            (self.det_path, self.manifest["artifact"]["sha256"]),
            (self.cls_path, self.manifest["companion_artifacts"][0]["sha256"]),
        ):
            if sha256_file(path) != want:
                raise RuntimeError(f"{path.name} changed since the manifest was made")
        available = ort.get_available_providers()
        providers = [p for p in self._wanted if p in available] or ["CPUExecutionProvider"]
        self._det = ort.InferenceSession(str(self.det_path), providers=providers)
        self._cls = ort.InferenceSession(str(self.cls_path), providers=providers)
        shape = self._det.get_inputs()[0].shape
        self._det_size = (int(shape[2]), int(shape[3]))
        n = len(
            self._cls.run(
                None,
                {
                    self._cls.get_inputs()[0].name: classifier_input(
                        np.zeros((CLS_SIZE, CLS_SIZE, 3), np.uint8)
                    )
                },
            )[0][0]
        )
        if n != len(CLASSES):
            raise RuntimeError(f"classifier has {n} classes, expected {len(CLASSES)}")
        self.predict(
            Frame("warmup", 0, datetime.now(UTC), 64, 36, "rgb", bytes(64 * 36 * 3)),
            Context(site_id="warmup"),
        )

    def predict(self, frame: Frame, ctx: Context) -> list[Detection]:
        if self._det is None or self._cls is None:
            raise RuntimeError("model not loaded")
        if frame.format != "rgb":
            raise ValueError(f"expected rgb, got {frame.format}")
        img = np.frombuffer(frame.data, dtype=np.uint8).reshape(frame.height, frame.width, 3)
        canvas, scale, pad = letterbox_centered(img, self._det_size)
        blob = np.ascontiguousarray((canvas / 255.0).transpose(2, 0, 1)[None], dtype=np.float32)
        raw = self._det.run(None, {self._det.get_inputs()[0].name: blob})[0][0]
        found = decode_detections(
            raw,
            scale,
            pad,
            (frame.width, frame.height),
            score_min=self.score_min,
            iou_max=self.iou_max,
        )[:MAX_CROPS]
        cls_in = self._cls.get_inputs()[0].name
        out: list[Detection] = []
        for box, p in found:
            x1, y1 = int(box[0] * frame.width), int(box[1] * frame.height)
            x2 = max(x1 + 1, int(np.ceil(box[2] * frame.width)))
            y2 = max(y1 + 1, int(np.ceil(box[3] * frame.height)))
            logits = self._cls.run(None, {cls_in: classifier_input(img[y1:y2, x1:x2])})[0][0]
            posture, behaviour = to_signals(probabilities(logits), cls_min=self.cls_min)
            out.append(
                Detection(
                    bbox=box,
                    cls="cow",
                    det_p=min(1.0, p),
                    posture=posture,
                    behaviour=behaviour,
                )
            )
        return out
