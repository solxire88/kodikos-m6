"""Training and evaluation helpers for the LightGBM detector (used by the notebook and the CLI).

    uv run --group ml python ml/train.py            # retrain from ml/data and write ml/model/

Splits, calibration and thresholds are decided on validation data only; the test farm is read
last. See ml/LABELS.md for the labels, the splits and the caveats.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, precision_recall_fscore_support

from barn_detection.ml import FEATURE_NAMES, LABELS

ML_DIR = Path(__file__).resolve().parent
DATA_DIR = ML_DIR / "data"
MODEL_DIR = ML_DIR / "model"
SICK = tuple(label for label in LABELS if label != "healthy")
RULE_COL = {
    "heat": "rule_possible_heat",
    "illness": "rule_possible_illness",
    "lameness": "rule_possible_lameness",
}
EMBARGO = timedelta(days=2)  # between train and validation, so one episode is not in both
TRAIN_SHARE = 0.75
PARAMS = {
    "objective": "multiclass",
    "num_class": len(LABELS),
    "learning_rate": 0.05,
    "num_leaves": 15,
    "min_data_in_leaf": 40,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "seed": 7,
    "verbose": -1,
    "num_threads": 4,
}


def load_farm(name: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    df = pd.read_csv(data_dir / f"{name}.csv.gz")
    df["as_of"] = pd.to_datetime(df["as_of"], utc=True)
    df["y"] = df["label"].map({label: i for i, label in enumerate(LABELS)})
    return df


def load_episodes(name: str, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    eps = pd.DataFrame(json.loads((data_dir / f"{name}_episodes.json").read_text()))
    for col in ("start", "end"):
        eps[col] = pd.to_datetime(eps[col], utc=True)
    return eps


def cow_groups(cows: list[str]) -> tuple[list[str], list[str]]:
    """Group A (trains) and group B (never trains): every 10 cows, positions 2, 5 and 8 go to B."""
    ordered = sorted(cows)
    b = [c for i, c in enumerate(ordered) if i % 10 in (2, 5, 8)]
    return [c for c in ordered if c not in b], b


@dataclass
class Splits:
    train: pd.DataFrame
    val: pd.DataFrame
    test: pd.DataFrame
    test_b: pd.DataFrame  # the test farm restricted to cows never used for training
    cows_a: list[str]
    cows_b: list[str]
    cut: pd.Timestamp


def split(train_farm: pd.DataFrame, test_farm: pd.DataFrame) -> Splits:
    a, b = cow_groups(sorted(train_farm["cow_id"].astype(str).unique()))
    t0, t1 = train_farm["as_of"].min(), train_farm["as_of"].max()
    cut = t0 + (t1 - t0) * TRAIN_SHARE
    mine = train_farm[train_farm["cow_id"].astype(str).isin(a)]
    return Splits(
        train=mine[mine["as_of"] < cut],
        val=mine[mine["as_of"] >= cut + EMBARGO],
        test=test_farm,
        test_b=test_farm[test_farm["cow_id"].astype(str).isin(b)],
        cows_a=a,
        cows_b=b,
        cut=cut,
    )


def class_weights(y: pd.Series) -> dict[int, float]:
    """Square-root inverse frequency: sick classes count more, without ignoring 'healthy'."""
    freq = y.value_counts(normalize=True)
    return {int(k): float(1 / np.sqrt(v)) for k, v in freq.items()}


def fit(train: pd.DataFrame, val: pd.DataFrame, rounds: int = 800) -> lgb.Booster:
    """Train on `train`, stop early on `val`. `booster.history` holds the learning curves."""
    weights = train["y"].map(class_weights(train["y"]))
    dtrain = lgb.Dataset(train[list(FEATURE_NAMES)], train["y"], weight=weights)
    dval = lgb.Dataset(val[list(FEATURE_NAMES)], val["y"], reference=dtrain)
    history: dict = {}
    booster = lgb.train(
        PARAMS,
        dtrain,
        num_boost_round=rounds,
        valid_sets=[dtrain, dval],
        valid_names=["train", "val"],
        callbacks=[lgb.early_stopping(40, verbose=False), lgb.record_evaluation(history)],
    )
    booster.history = history  # type: ignore[attr-defined]
    return booster


def raw_probs(booster: lgb.Booster, df: pd.DataFrame) -> np.ndarray:
    return np.asarray(
        booster.predict(df[list(FEATURE_NAMES)], num_iteration=booster.best_iteration)
    )


def fit_calibration(raw: np.ndarray, y: np.ndarray) -> dict[str, dict[str, list[float]]]:
    """One isotonic curve per class (one-vs-rest), fitted on validation data only."""
    out = {}
    for j, label in enumerate(LABELS):
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        iso.fit(raw[:, j], (y == j).astype(float))
        out[label] = {"x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()}
    return out


def apply_calibration(raw: np.ndarray, cal: dict[str, dict[str, list[float]]]) -> np.ndarray:
    out = np.empty_like(raw)
    for j, label in enumerate(LABELS):
        out[:, j] = np.interp(raw[:, j], cal[label]["x"], cal[label]["y"])
    total = out.sum(axis=1, keepdims=True)
    total[total == 0] = 1.0
    return out / total


def pick_thresholds(probs: np.ndarray, y: np.ndarray) -> dict[str, float]:
    """Per sick class, the probability threshold with the best F1 on validation data."""
    out = {}
    for label in SICK:
        j = LABELS.index(label)
        best_f1, best_t = -1.0, 0.5
        for t in np.linspace(0.05, 0.95, 91):
            pred = probs[:, j] >= t
            tp = int((pred & (y == j)).sum())
            fp = int((pred & (y != j)).sum())
            fn = int((~pred & (y == j)).sum())
            f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
            if f1 > best_f1:
                best_f1, best_t = f1, float(t)
        out[label] = round(best_t, 2)
    return out


def decide(probs: np.ndarray, thresholds: dict[str, float]) -> np.ndarray:
    """Predicted label index per row (same rule as `MlModel.decide`)."""
    healthy = LABELS.index("healthy")
    pred = np.full(len(probs), healthy)
    best_p = probs[:, healthy].copy()
    for label in SICK:
        j = LABELS.index(label)
        take = (probs[:, j] >= thresholds[label]) & ((pred == healthy) | (probs[:, j] > best_p))
        pred[take] = j
        best_p[take] = probs[take, j]
    return pred


# Alert policy. A row-level F1 threshold flags a cow on every single point, which is far noisier
# than an alert people can act on. The policy adds what the rules already have: a sick label must
# hold for several points in a row (persistence), and its threshold and persistence are chosen on
# validation data to find as many episodes as possible within a false-alert budget.
BUDGET_FA = 1.0  # false alerts per 100 cows per day (the rules make about 0.6 on the test farm)
THRESHOLD_GRID = tuple(round(float(t), 2) for t in np.arange(0.30, 0.96, 0.05))
PERSIST_GRID = (1, 2, 3, 4)


def persisted(df: pd.DataFrame, pred: np.ndarray, persist: dict[str, int]) -> np.ndarray:
    """A sick label stands at a point only if it was predicted at that point and the
    `persist[label] - 1` points before it for the same cow; otherwise the point is healthy.
    Same rule as `MlScorer.predict`."""
    healthy = LABELS.index("healthy")
    out = np.full(len(pred), healthy)
    cows = df["cow_id"].astype(str).to_numpy()
    order = np.lexsort((df["as_of"].to_numpy(), cows))
    run, prev_cow, prev_label = 0, None, healthy
    for i in order:
        label = int(pred[i])
        run = run + 1 if (cows[i] == prev_cow and label == prev_label) else 1
        prev_cow, prev_label = cows[i], label
        if label != healthy and run >= persist.get(LABELS[label], 1):
            out[i] = label
    return out


def decide_rows(
    df: pd.DataFrame, probs: np.ndarray, thresholds: dict[str, float], persist: dict[str, int]
) -> np.ndarray:
    """Predicted label index per row with the full policy (threshold, then persistence)."""
    return persisted(df, decide(probs, thresholds), persist)


def pick_policy(
    df: pd.DataFrame,
    probs: np.ndarray,
    episodes: pd.DataFrame,
    budget: float = BUDGET_FA,
) -> tuple[dict[str, float], dict[str, int]]:
    """Per sick label the (threshold, persistence) that finds the most episodes on `df` with at
    most `budget` false alerts per 100 cows per day. If none fits, the fewest false alerts."""
    healthy = LABELS.index("healthy")
    thresholds: dict[str, float] = {}
    persist: dict[str, int] = {}
    for label in SICK:
        j = LABELS.index(label)
        best: tuple[Any, ...] | None = None
        for t in THRESHOLD_GRID:
            raw = np.where(probs[:, j] >= t, j, healthy)
            for n in PERSIST_GRID:
                flag = persisted(df, raw, {label: n}) == j
                rep = episode_report(df, episodes, {label: flag}).loc[label]
                fa, found = float(rep["false_alerts_per_100_cows_day"]), float(rep["found_%"])
                found = 0.0 if np.isnan(found) else found
                score = (fa <= budget, found if fa <= budget else -fa, -fa, -n)
                if best is None or score > best[0]:
                    best = (score, t, n)
        assert best is not None
        thresholds[label], persist[label] = best[1], best[2]
    return thresholds, persist


def class_report(y: np.ndarray, pred: np.ndarray) -> pd.DataFrame:
    p, r, f, s = precision_recall_fscore_support(
        y, pred, labels=list(range(len(LABELS))), zero_division=0
    )
    return pd.DataFrame(
        {"precision": p, "recall": r, "f1": f, "support": s}, index=list(LABELS)
    ).round(3)


def rule_report(df: pd.DataFrame) -> pd.DataFrame:
    """The rules as binary detectors of their own label, on the same rows."""
    rows = {}
    for label, col in RULE_COL.items():
        y = (df["label"] == label).to_numpy()
        pred = df[col].to_numpy().astype(bool)
        tp, fp, fn = int((pred & y).sum()), int((pred & ~y).sum()), int((~pred & y).sum())
        rows[label] = {
            "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp else 0.0,
            "support": int(y.sum()),
        }
    return pd.DataFrame(rows).T.round(3)


def pr_auc(df: pd.DataFrame, probs: np.ndarray) -> pd.Series:
    return pd.Series(
        {
            label: average_precision_score(
                df["y"] == LABELS.index(label), probs[:, LABELS.index(label)]
            )
            for label in SICK
        }
    ).round(3)


def episode_report(
    df: pd.DataFrame, episodes: pd.DataFrame, flagged: dict[str, np.ndarray], min_gap_h: float = 12
) -> pd.DataFrame:
    """Per label and method: episodes found, median lead time, and false alerts per 100 cows/day.

    `flagged[label]` is a boolean array over df rows (the method says 'this label now').
    A true episode is *found* if the method flags its label on that cow at any point inside the
    episode; the lead time is the first such flag minus the episode start. A *false alert* is a
    run of flags (merged when closer than `min_gap_h`) that overlaps no true episode of that
    label on that cow.
    """
    rows = []
    cows = df["cow_id"].nunique()
    days = (df["as_of"].max() - df["as_of"].min()).total_seconds() / 86400
    for label, flags in flagged.items():
        eps = episodes[episodes["label"] == label]
        sub = df.assign(flag=flags)
        found, leads, false_runs = 0, [], 0
        for cow, g in sub.groupby("cow_id"):
            g = g.sort_values("as_of")
            cow_eps = eps[eps["cow_id"].astype(str) == str(cow)]
            hits = g.loc[g["flag"], "as_of"]
            for e in cow_eps.itertuples():
                inside = hits[(hits >= e.start) & (hits < e.end)]
                if len(inside):
                    found += 1
                    leads.append((inside.iloc[0] - e.start).total_seconds() / 3600)
            run_start = prev = None
            for ts in hits:
                if prev is None or (ts - prev) > timedelta(hours=min_gap_h):
                    if run_start is not None:
                        false_runs += _is_false(cow_eps, run_start, prev)
                    run_start = ts
                prev = ts
            if run_start is not None:
                false_runs += _is_false(cow_eps, run_start, prev)
        n_eps = int(
            sum(
                (
                    (df["cow_id"].astype(str) == str(e.cow_id))
                    & (df["as_of"] >= e.start)
                    & (df["as_of"] < e.end)
                ).any()
                for e in eps.itertuples()
            )
        )
        rows.append(
            {
                "label": label,
                "episodes": n_eps,
                "found": found,
                "found_%": round(100 * found / n_eps, 1) if n_eps else float("nan"),
                "median_lead_h": round(float(np.median(leads)), 1) if leads else float("nan"),
                "false_alerts_per_100_cows_day": round(100 * false_runs / (cows * days), 2),
            }
        )
    return pd.DataFrame(rows).set_index("label")


def _is_false(cow_eps: pd.DataFrame, a: pd.Timestamp, b: pd.Timestamp) -> int:
    return int(not ((cow_eps["start"] <= b) & (cow_eps["end"] > a)).any())


def save_model(
    booster: lgb.Booster,
    calibration: dict,
    thresholds: dict[str, float],
    metrics: dict,
    model_dir: Path = MODEL_DIR,
    persist: dict[str, int] | None = None,
) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(model_dir / "model.txt"), num_iteration=booster.best_iteration)
    meta = {
        "model_version": "lgbm-v0.1-sim",
        "trained_on": "simulated data only (source: sim), see ml/LABELS.md",
        "labels": list(LABELS),
        "features": list(FEATURE_NAMES),
        "thresholds": thresholds,
        "persist": persist or {},
        "budget_false_alerts_per_100_cows_day": BUDGET_FA,
        "calibration": calibration,
        "best_iteration": int(booster.best_iteration),
        "params": PARAMS,
        "metrics": metrics,
    }
    (model_dir / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


def main() -> int:
    train_farm, test_farm = load_farm("farm11"), load_farm("farm12")
    s = split(train_farm, test_farm)
    booster = fit(s.train, s.val)
    raw_val = raw_probs(booster, s.val)
    cal = fit_calibration(raw_val, s.val["y"].to_numpy())
    thr, persist = pick_policy(s.val, apply_calibration(raw_val, cal), load_episodes("farm11"))
    probs = apply_calibration(raw_probs(booster, s.test), cal)
    report = class_report(s.test["y"].to_numpy(), decide_rows(s.test, probs, thr, persist))
    save_model(booster, cal, thr, {"test": report.to_dict()}, persist=persist)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
