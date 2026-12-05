"""Which adapter serves a scheduled model name. Unknown or unavailable models are skipped."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from barn_contracts.model_adapter import CowModel
from barn_vision.mock_model import MockCowModel
from barn_vision.onnx_detector import OnnxCowDetector
from barn_vision.onnx_yolo import CLS_FILE, DET_FILE, OnnxYoloCowModel
from barn_vision.onnx_yolo import NAME as YOLO11

log = logging.getLogger("barn_vision")

MOCK = "mock-cow-behaviour"
# The seed and the simulator register the contract's mock manifest under this identity.
CONTRACT_MOCK = ("cow-behav", "0.0.0-mock")
YOLOX = "yolox-nano-cow"
YOLOX_FILE = "yolox_nano.onnx"


class ModelUnavailable(Exception):
    pass


def create_model(name: str, version: str, *, store: Path | None = None, seed: int = 0) -> CowModel:
    """Build and load the adapter for `name`. `version` must match the adapter's manifest."""
    store = store or Path(os.environ.get("MODEL_STORE", "./storage/models"))
    model: CowModel
    if (name, version) == CONTRACT_MOCK:
        # Same mock behaviour, served and reported under the identity the seeded database
        # schedules (observations carry the manifest's name and version, and the orchestrator
        # only accepts models it has registered).
        model = MockCowModel(seed=seed)
        model.manifest = {**model.manifest, "name": name, "version": version}
        try:
            model.load()
        except Exception as err:
            raise ModelUnavailable(f"{name}: load failed ({type(err).__name__}: {err})") from err
        return model
    if name == MOCK:
        model = MockCowModel(seed=seed)
    elif name == YOLOX:
        path = store / YOLOX_FILE
        if not path.is_file():
            raise ModelUnavailable(f"{name}: {path} not found")
        model = OnnxCowDetector(path)
    elif name == YOLO11:
        det, cls = store / DET_FILE, store / CLS_FILE
        for path in (det, cls):
            if not path.is_file():
                raise ModelUnavailable(f"{name}: {path} not found")
        model = OnnxYoloCowModel(det, cls)
    else:
        raise ModelUnavailable(f"{name}: no adapter")
    if model.manifest["version"] != version:
        raise ModelUnavailable(
            f"{name}: scheduled {version}, adapter is {model.manifest['version']}"
        )
    try:
        model.load()
    except Exception as err:
        raise ModelUnavailable(f"{name}: load failed ({type(err).__name__}: {err})") from err
    return model
