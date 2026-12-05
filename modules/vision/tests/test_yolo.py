"""YOLO11 two-stage adapter: pre/post-processing and label mapping (no model files needed)."""

import os
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from barn_contracts import errors
from barn_contracts.model_adapter import Context, Frame
from barn_vision.onnx_yolo import (
    CLASSES,
    CLS_FILE,
    DET_FILE,
    OnnxYoloCowModel,
    classifier_input,
    decode_detections,
    letterbox_centered,
    make_manifest,
    probabilities,
    to_signals,
)


def probs(label: str, p: float = 0.9) -> np.ndarray:
    out = np.full(len(CLASSES), (1 - p) / (len(CLASSES) - 1))
    out[CLASSES.index(label)] = p
    return out


@pytest.mark.parametrize(
    ("label", "posture", "behaviour"),
    [
        ("lying", "lying", "none"),
        ("standing", "standing", "none"),
        ("eating", "standing", "eating"),
        ("drinking", "standing", "drinking"),
        ("walking", "standing", "walking"),
        ("mounting", "standing", "mounting"),
    ],
)
def test_label_mapping(label, posture, behaviour):
    pos, beh = to_signals(probs(label), cls_min=0.5)
    assert (pos.label, beh.label) == (posture, behaviour)
    assert pos.p == beh.p == pytest.approx(0.9)


def test_unsure_classifier_says_unknown():
    pos, beh = to_signals(np.full(6, 1 / 6), cls_min=0.5)
    assert (pos.label, pos.p, beh.label, beh.p) == ("unknown", 0.0, "none", 0.0)


def test_probabilities_accepts_softmax_output_and_raw_logits():
    p = probs("eating", 0.7)
    assert probabilities(p) == pytest.approx(p)
    logits = np.array([0.1, 3.0, -1.0, 0.0, 0.2, -0.5])
    out = probabilities(logits)
    assert out.sum() == pytest.approx(1.0) and out.argmax() == 1


def test_letterbox_is_centred_and_boxes_map_back_to_the_frame():
    img = np.zeros((360, 640, 3), np.uint8)
    canvas, scale, (px, py) = letterbox_centered(img, (640, 640))
    assert canvas.shape == (640, 640, 3) and scale == 1.0 and (px, py) == (0.0, 140.0)
    # A box covering the right half of the frame, in canvas pixels: x 320..640, y 140..500.
    raw = np.zeros((5, 1))
    raw[:, 0] = [480, 320, 320, 360, 0.8]
    ((box, p),) = decode_detections(raw, scale, (px, py), (640, 360), score_min=0.5, iou_max=0.7)
    assert box == pytest.approx((0.5, 0.0, 1.0, 1.0)) and p == pytest.approx(0.8)


def test_low_scores_are_dropped_and_overlaps_merged():
    raw = np.array(
        [[100, 102, 400], [100, 100, 300], [50, 50, 50], [50, 50, 50], [0.9, 0.8, 0.2]], float
    )
    found = decode_detections(raw, 1.0, (0.0, 0.0), (640, 640), score_min=0.5, iou_max=0.7)
    assert len(found) == 1 and found[0][1] == pytest.approx(0.9)


def test_classifier_input_shape_and_range_for_any_crop():
    for shape in ((40, 90), (300, 120), (1, 1)):
        x = classifier_input(np.full((*shape, 3), 255, np.uint8))
        assert x.shape == (1, 3, 224, 224) and x.dtype == np.float32
        assert x.min() == pytest.approx(1.0) and x.max() == pytest.approx(1.0)


def test_manifest_is_valid(tmp_path):
    d, c = tmp_path / DET_FILE, tmp_path / CLS_FILE
    d.write_bytes(b"det")
    c.write_bytes(b"cls")
    m = make_manifest(d, c)
    assert errors("model-manifest", m) == []
    assert "behaviour.mounting" in m["capabilities"] and m["licence"] == "AGPL-3.0-only"
    assert m["artifact"]["path"] == DET_FILE and m["companion_artifacts"][0]["path"] == CLS_FILE


def test_load_refuses_a_changed_file(tmp_path):
    d, c = tmp_path / DET_FILE, tmp_path / CLS_FILE
    d.write_bytes(b"det")
    c.write_bytes(b"cls")
    model = OnnxYoloCowModel(d, c)
    c.write_bytes(b"changed")
    pytest.importorskip("onnxruntime")
    with pytest.raises(RuntimeError, match="changed since"):
        model.load()


STORE = Path(os.environ.get("TEST_YOLO_STORE", "/nonexistent"))


@pytest.mark.skipif(
    not (STORE / DET_FILE).is_file(),
    reason="set TEST_YOLO_STORE to the folder with both ONNX files",
)
def test_real_models_load_and_run_on_a_blank_frame():
    model = OnnxYoloCowModel(STORE / DET_FILE, STORE / CLS_FILE)
    model.load()
    f = Frame("cam1", 1, datetime.now(UTC), 640, 360, "rgb", bytes(640 * 360 * 3))
    assert model.predict(f, Context(site_id="t")) == []
