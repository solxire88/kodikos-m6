"""LightGBM scorer that predicts what a cow's recent behaviour looks like: the labels.

The model reads the same herd-corrected z-scores the rules use (`Signals`), over several
windows, and returns one calibrated probability per label (see `ml/LABELS.md`):

    healthy | heat | illness | lameness

It runs in SHADOW beside the rules (brief 3.4, version 1): it predicts, logs and counts, but
never opens, changes or closes an alert. An LLM is never involved.

`feature_vector` is the one place features are defined. The training script
(`ml/build_dataset.py`) and the live scorer both call it, so a model never sees a feature at
serving time that was computed differently during training.

Only lightgbm and numpy are needed here; scikit-learn, pandas and matplotlib are for training
(dependency group `ml`). Calibration is stored as plain arrays and applied with numpy.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from barn_detection.rules import last_complete_window
from barn_detection.signals import Signals

log = logging.getLogger("barn_detection.ml")

LABELS = ("healthy", "heat", "illness", "lameness")
SIGNALS = (
    "feeding_min",
    "feed_visits",
    "lying_min",
    "rumination_min",
    "activity_index",
    "body_temp_c",
)
# Windows (3 h each) averaged into one feature: 9 h, 24 h and 48 h.
SPANS = (3, 8, 16)
MIN_SHARE = 0.5  # a span needs at least this share of its windows valid, else the feature is NaN

FEATURE_NAMES: tuple[str, ...] = (
    *(f"{s}__z_last" for s in SIGNALS),
    *(f"{s}__z_mean_{n}w" for s in SIGNALS for n in SPANS),
    *(f"{s}__delta_last" for s in SIGNALS),
    "valid_share_16w",
)

DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[2] / "ml" / "model"


def feature_vector(sig: Signals, cow_id: str, as_of: datetime) -> list[float]:
    """Features for one cow at `as_of`, built from windows that were complete by then.

    z is the herd-corrected robust z of a window against the cow's own baseline. A window with
    no usable value or no baseline (outage, low coverage, too little history) is missing, not
    zero: it is NaN, and LightGBM handles NaN natively.
    """
    last = last_complete_window(sig, as_of)
    longest = max(SPANS)
    zc: dict[str, list[float | None]] = {}
    delta_last: dict[str, float] = {}
    valid = 0
    for s in SIGNALS:
        series: list[float | None] = []
        for k in range(longest):
            d = sig.dev(cow_id, s, last - k * sig.window)
            series.append(None if d is None else d.zc)
            if k == 0 and d is not None:
                delta_last[s] = d.value - d.median
        zc[s] = series
        valid += sum(v is not None for v in series)

    nan = float("nan")
    out: list[float] = [zc[s][0] if zc[s][0] is not None else nan for s in SIGNALS]  # type: ignore[misc]
    for s in SIGNALS:
        for n in SPANS:
            vals = [v for v in zc[s][:n] if v is not None]
            out.append(
                sum(vals) / len(vals) if len(vals) >= max(1, math.ceil(n * MIN_SHARE)) else nan
            )
    out.extend(delta_last.get(s, nan) for s in SIGNALS)
    out.append(valid / (len(SIGNALS) * longest))
    return out


@dataclass(frozen=True)
class Prediction:
    cow_id: str
    as_of: datetime
    label: str
    probability: float  # calibrated probability of `label`
    probabilities: dict[str, float]  # every label, sums to 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "cow_id": self.cow_id,
            "as_of": self.as_of.isoformat().replace("+00:00", "Z"),
            "label": self.label,
            "probability": round(self.probability, 4),
            "probabilities": {k: round(v, 4) for k, v in self.probabilities.items()},
        }


class MlModel:
    """A trained booster, its per-class calibration and its decision thresholds."""

    def __init__(self, booster: Any, meta: dict[str, Any]) -> None:
        self.booster = booster
        self.meta = meta
        if tuple(meta["labels"]) != LABELS or tuple(meta["features"]) != FEATURE_NAMES:
            raise ValueError("model was trained with other labels or features than this code")
        self.thresholds: dict[str, float] = meta["thresholds"]
        # A sick label stands only after this many points in a row predicted it (default 1).
        self.persist: dict[str, int] = {k: int(v) for k, v in meta.get("persist", {}).items()}
        self.calibration: dict[str, tuple[np.ndarray, np.ndarray]] = {
            k: (np.asarray(v["x"], dtype=float), np.asarray(v["y"], dtype=float))
            for k, v in meta["calibration"].items()
        }

    @property
    def max_persist(self) -> int:
        return max([1, *self.persist.values()])

    @property
    def version(self) -> str:
        return str(self.meta["model_version"])

    @classmethod
    def load(cls, directory: Path = DEFAULT_MODEL_DIR) -> MlModel:
        import lightgbm as lgb

        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        booster = lgb.Booster(model_file=str(directory / "model.txt"))
        return cls(booster, meta)

    def probabilities(self, rows: np.ndarray) -> np.ndarray:
        """Calibrated class probabilities, one row per input row, each row summing to 1."""
        raw = np.asarray(self.booster.predict(rows), dtype=float).reshape(len(rows), len(LABELS))
        cal = np.empty_like(raw)
        for j, label in enumerate(LABELS):
            xs, ys = self.calibration[label]
            cal[:, j] = np.interp(raw[:, j], xs, ys)
        total = cal.sum(axis=1, keepdims=True)
        total[total == 0] = 1.0
        return cal / total

    def decide(self, probs: np.ndarray) -> tuple[str, float]:
        """The label for one probability row: the most likely sick label past its threshold.

        'healthy' is the default. A sick label wins only when its probability reaches the
        threshold chosen on validation data, whatever 'healthy' scores.
        """
        best, best_p = "healthy", float(probs[LABELS.index("healthy")])
        for j, label in enumerate(LABELS):
            if label == "healthy":
                continue
            p = float(probs[j])
            if p >= self.thresholds[label] and (
                best == "healthy" or p > float(probs[LABELS.index(best)])
            ):
                best, best_p = label, p
        return best, best_p


class MlScorer:
    """Scores every cow with data, using the Signals the engine already holds."""

    def __init__(self, model: MlModel, shadow_log: Path | None = None) -> None:
        self.model = model
        self.shadow_log = shadow_log

    def _points(self, sig: Signals, as_of: datetime, cow: str) -> list[list[float] | None]:
        """Feature vectors for the newest point and the ones before it, `None` when empty."""
        out: list[list[float] | None] = []
        for k in range(self.model.max_persist):
            vec = feature_vector(sig, cow, as_of - k * sig.window)
            empty = all(math.isnan(v) for v in vec[:-1])  # no usable window at all
            out.append(None if empty else vec)
        return out

    def predict(self, sig: Signals, as_of: datetime, cows: list[str]) -> list[Prediction]:
        """One prediction per cow with data now. The label is the model's decision at `as_of`,
        kept only when the same sick label also held at the previous points the policy asks for
        (`persist`); otherwise the cow is `healthy`. The probabilities are those of `as_of`."""
        history = {cow: self._points(sig, as_of, cow) for cow in cows}
        cows = [c for c in cows if history[c][0] is not None]
        if not cows:
            return []
        n = self.model.max_persist
        flat = [v for c in cows for v in history[c] if v is not None]
        probs = iter(self.model.probabilities(np.asarray(flat, dtype=float)))
        out = []
        for cow in cows:
            decided: list[tuple[str, float, np.ndarray] | None] = []
            for vec in history[cow][:n]:
                if vec is None:
                    decided.append(None)
                    continue
                p = next(probs)
                decided.append((*self.model.decide(p), p))
            assert decided[0] is not None
            label, prob, p0 = decided[0]
            need = self.model.persist.get(label, 1)
            if label != "healthy" and not all(
                d is not None and d[0] == label for d in decided[:need]
            ):
                label, prob = "healthy", float(p0[LABELS.index("healthy")])
            out.append(
                Prediction(
                    cow, as_of, label, prob, {lab: float(p0[j]) for j, lab in enumerate(LABELS)}
                )
            )
        return out

    def log_shadow(self, predictions: list[Prediction]) -> None:
        """Append sick predictions to the shadow log (one JSON object per line)."""
        if self.shadow_log is None:
            return
        sick = [p for p in predictions if p.label != "healthy"]
        if not sick:
            return
        self.shadow_log.parent.mkdir(parents=True, exist_ok=True)
        with self.shadow_log.open("a", encoding="utf-8") as fh:
            for p in sick:
                fh.write(
                    json.dumps(
                        {**p.to_dict(), "model_version": self.model.version, "mode": "shadow"}
                    )
                    + "\n"
                )


def load_scorer(directory: Path | None, shadow_log: Path | None) -> MlScorer | None:
    """The scorer, or None when ML is off or no trained model is there (the rules run alone)."""
    path = directory or DEFAULT_MODEL_DIR
    if not (path / "model.txt").exists():
        log.info("no model in %s: ML scoring is off", path)
        return None
    try:
        return MlScorer(MlModel.load(path), shadow_log)
    except Exception:
        log.exception("could not load the model in %s: ML scoring is off", path)
        return None
