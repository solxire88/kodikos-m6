"""The LightGBM scorer: features, labels, shadow behaviour and the shipped model.

A toy model is trained here on synthetic herds (tests/helpers.py), so nothing depends on the
real training data. Simulated data only.
"""

import json
import math
from datetime import timedelta

import lightgbm as lgb
import numpy as np
import pytest

from barn_detection.config import Settings
from barn_detection.ml import (
    DEFAULT_MODEL_DIR,
    FEATURE_NAMES,
    LABELS,
    MlModel,
    MlScorer,
    feature_vector,
    load_scorer,
)
from barn_detection.signals import Signals
from tests.helpers import COWS, DAY0, FEVER, HEAT, LAME, NOW, RULES, alerts_of, engine, windows

SICK = {"heat": HEAT, "illness": FEVER, "lameness": LAME}
START = NOW - timedelta(days=1)  # episodes run for the last day of the data


def signals(rows) -> Signals:
    sig = Signals(RULES, 0.6)
    sig.load(rows)
    return sig


def herd(seed, cows_by_label):
    eps = [(cow, START, NOW + timedelta(hours=3), SICK[lab]) for lab, cow in cows_by_label.items()]
    return windows(seed=seed, episodes=eps)


def toy_model(tmp_path, rows_seeds=(1, 2, 3)):
    """Train a tiny model on synthetic herds where a few cows are heat / ill / lame."""
    x, y = [], []
    for seed in rows_seeds:
        picks = {"heat": COWS[seed], "illness": COWS[seed + 5], "lameness": COWS[seed + 10]}
        sig = signals(herd(seed, picks))
        for cow in COWS:
            for h in (-30, -24, -6, 0):  # before the episode and well into it
                at = NOW + timedelta(hours=h)
                x.append(feature_vector(sig, cow, at))
                sick = [lab for lab, c in picks.items() if c == cow and at >= START]
                y.append(LABELS.index(sick[0]) if sick else 0)
    params = {"objective": "multiclass", "num_class": len(LABELS), "verbose": -1,
              "min_data_in_leaf": 2, "num_leaves": 7, "learning_rate": 0.2, "seed": 1}  # fmt: skip
    booster = lgb.train(params, lgb.Dataset(np.array(x, dtype=float), y), num_boost_round=40)
    ident = {lab: {"x": [0.0, 1.0], "y": [0.0, 1.0]} for lab in LABELS}
    meta = {
        "model_version": "toy",
        "labels": list(LABELS),
        "features": list(FEATURE_NAMES),
        "thresholds": {"heat": 0.5, "illness": 0.5, "lameness": 0.5},
        "calibration": ident,
    }
    (tmp_path).mkdir(exist_ok=True)
    booster.save_model(str(tmp_path / "model.txt"))
    (tmp_path / "meta.json").write_text(json.dumps(meta))
    return tmp_path


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    return toy_model(tmp_path_factory.mktemp("model"))


# ------------------------------------------------------------------ features
def test_feature_vector_has_one_value_per_declared_feature():
    sig = signals(herd(1, {"illness": COWS[3]}))
    vec = feature_vector(sig, COWS[0], NOW)
    assert len(vec) == len(FEATURE_NAMES) and not any(math.isnan(v) for v in vec)
    assert vec[-1] == 1.0  # every cell had data


def test_a_fever_shows_in_the_temperature_features_and_a_normal_cow_does_not():
    sig = signals(herd(1, {"illness": COWS[3]}))
    sick = dict(zip(FEATURE_NAMES, feature_vector(sig, COWS[3], NOW), strict=True))
    well = dict(zip(FEATURE_NAMES, feature_vector(sig, COWS[4], NOW), strict=True))
    assert sick["body_temp_c__z_mean_3w"] > 3 and sick["body_temp_c__delta_last"] > 1
    assert sick["feeding_min__z_mean_3w"] < -1
    assert abs(well["body_temp_c__z_mean_3w"]) < 1.5


def test_missing_data_is_nan_not_zero():
    gap = (
        COWS[0],
        DAY0 + timedelta(days=15),
        DAY0 + timedelta(days=17),
    )
    sig = signals(windows(drop=[gap]))
    vec = feature_vector(sig, COWS[0], NOW)
    assert all(math.isnan(v) for v in vec[: len(FEATURE_NAMES) - 1])
    assert 0.0 < vec[-1] < 0.5  # only the windows before the gap count
    assert not any(math.isnan(v) for v in feature_vector(sig, COWS[1], NOW))


# ------------------------------------------------------------------ the model
def test_a_model_trained_with_other_features_is_refused(tmp_path, model_dir):
    meta = json.loads((model_dir / "meta.json").read_text())
    meta["features"] = meta["features"][:-1]
    (tmp_path / "model.txt").write_text((model_dir / "model.txt").read_text())
    (tmp_path / "meta.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="other labels or features"):
        MlModel.load(tmp_path)
    assert load_scorer(tmp_path, None) is None  # the rules run alone


def test_no_model_directory_means_no_scorer(tmp_path):
    assert load_scorer(tmp_path / "missing", None) is None


def test_probabilities_sum_to_one_and_decide_defaults_to_healthy(model_dir):
    model = MlModel.load(model_dir)
    sig = signals(herd(9, {"illness": COWS[2]}))
    rows = np.array([feature_vector(sig, c, NOW) for c in COWS[:5]], dtype=float)
    probs = model.probabilities(rows)
    assert probs.shape == (5, len(LABELS)) and np.allclose(probs.sum(axis=1), 1.0)
    unsure = np.array([0.4, 0.2, 0.2, 0.2])
    assert model.decide(unsure) == ("healthy", 0.4)
    assert model.decide(np.array([0.2, 0.1, 0.6, 0.1])) == ("illness", 0.6)


def test_the_toy_model_predicts_each_label_on_an_unseen_herd(model_dir):
    picks = {"heat": COWS[20], "illness": COWS[25], "lameness": COWS[30]}
    sig = signals(herd(42, picks))  # a seed the model never saw
    scorer = MlScorer(MlModel.load(model_dir))
    got = {p.cow_id: p.label for p in scorer.predict(sig, NOW, COWS)}
    assert got[COWS[25]] == "illness"
    assert sum(label != "healthy" for label in got.values()) <= 6  # mostly quiet on healthy cows


def test_persistence_holds_back_a_label_until_it_has_lasted(model_dir, tmp_path):
    picks = {"illness": COWS[25]}
    sig = signals(herd(42, picks))
    cow = COWS[25]
    quick = MlScorer(MlModel.load(model_dir))  # persistence 1: every point stands alone
    meta = json.loads((model_dir / "meta.json").read_text())
    slow_dir = tmp_path / "slow"
    slow_dir.mkdir()
    (slow_dir / "model.txt").write_bytes((model_dir / "model.txt").read_bytes())
    (slow_dir / "meta.json").write_text(json.dumps({**meta, "persist": {"illness": 5}}))
    slow = MlScorer(MlModel.load(slow_dir))
    assert slow.model.max_persist == 5 and quick.model.max_persist == 1

    def label(scorer, at):
        return {p.cow_id: p.label for p in scorer.predict(sig, at, [cow])}[cow]

    early = [START + timedelta(hours=h) for h in (3, 6, 9, 12)]  # the episode has just begun
    # somewhere early the single-point model already says illness; five points in a row cannot
    # have held yet, so the persistent scorer keeps quiet there
    flagged_early = [at for at in early if label(quick, at) == "illness"]
    assert flagged_early, "the toy model should notice the fever early"
    assert all(label(slow, at) == "healthy" for at in flagged_early[:1])
    assert label(slow, NOW) == label(quick, NOW) == "illness"  # a day in: it has held


def test_a_cow_with_no_usable_window_gets_no_prediction(model_dir):
    rows = [r for r in windows() if r.cow_id != COWS[0]]
    scorer = MlScorer(MlModel.load(model_dir))
    preds = scorer.predict(signals(rows), NOW, COWS)
    assert COWS[0] not in {p.cow_id for p in preds}


# ------------------------------------------------------------------ in the engine (shadow)
def fever_engine(scorer, budget=None):
    eng, repo = engine(herd(1, {"illness": COWS[3]}), budget=budget)
    eng.scorer = scorer
    return eng, repo


def test_shadow_mode_never_changes_which_alerts_open(model_dir, tmp_path):
    plain, plain_repo = fever_engine(None)
    plain.run(NOW)
    log = tmp_path / "shadow.jsonl"
    shadow, repo = fever_engine(MlScorer(MlModel.load(model_dir), log))
    rep = shadow.run(NOW)
    assert sorted(a["dedup_key"] for a in repo.alerts.values()) == sorted(
        a["dedup_key"] for a in plain_repo.alerts.values()
    )
    assert alerts_of(repo, "possible_illness", COWS[3])
    assert rep.ml_scored == len(COWS) and rep.ml_flagged.get("illness", 0) >= 1
    assert rep.ml_agree >= 1 and not rep.ml_error
    lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert lines and all(line["mode"] == "shadow" and line["label"] != "healthy" for line in lines)
    assert {"cow_id", "probability", "probabilities", "model_version"} <= set(lines[0])


def test_a_failing_model_does_not_stop_the_rules(model_dir):
    class Broken(MlScorer):
        def predict(self, *a, **k):
            raise RuntimeError("boom")

    eng, repo = fever_engine(Broken(MlModel.load(model_dir)))
    rep = eng.run(NOW)
    assert rep.ml_error and rep.opened >= 1 and alerts_of(repo, "possible_illness", COWS[3])
    ml_check = next(c for c in eng.health()["checks"] if c["name"] == "ml_scored")
    assert ml_check["status"] == "degraded"


def test_predict_labels_opens_no_alert(model_dir):
    eng, repo = fever_engine(MlScorer(MlModel.load(model_dir)))
    preds = eng.predict_labels(NOW)
    assert {p.cow_id: p.label for p in preds}[COWS[3]] == "illness"
    assert repo.alerts == {}


def test_predict_labels_needs_a_model():
    eng, _ = engine()
    with pytest.raises(RuntimeError, match="no model"):
        eng.predict_labels(NOW)


def test_ml_mode_is_off_or_shadow_only(monkeypatch):
    monkeypatch.setenv("ML_MODE", "alerts")
    with pytest.raises(ValueError, match="never opens alerts"):
        Settings.from_env()
    monkeypatch.setenv("ML_MODE", "off")
    assert Settings.from_env().ml_mode == "off"


# ------------------------------------------------------------------ the shipped model
@pytest.mark.skipif(not (DEFAULT_MODEL_DIR / "model.txt").exists(), reason="no trained model")
def test_the_shipped_model_matches_this_code_and_its_labels_are_documented():
    model = MlModel.load(DEFAULT_MODEL_DIR)
    assert tuple(model.meta["labels"]) == LABELS
    assert set(model.thresholds) == set(LABELS) - {"healthy"}
    assert "simulated" in model.meta["trained_on"]
    labels_doc = (DEFAULT_MODEL_DIR.parent / "LABELS.md").read_text(encoding="utf-8")
    assert all(f"`{label}`" in labels_doc for label in LABELS)
    sig = signals(herd(5, {"illness": COWS[7]}))
    probs = model.probabilities(np.array([feature_vector(sig, c, NOW) for c in COWS], dtype=float))
    assert np.allclose(probs.sum(axis=1), 1.0)
