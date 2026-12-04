"""Shadow comparison: how much two model versions agree on the same frames.

Observations of both models are aligned by (cam_id, frame_seq): a shadow model runs on the same
grabbed frames as the live one. Within a frame the tracks of the two models are paired by best
box overlap (IoU 0.5 or more). Per signal:
- `detection`: share of tracks that found a partner, averaged over frames (both empty = 1).
- `posture`: share of pairs with the same posture label.
- `behaviour.<label>`: pairs where both say the label divided by pairs where either does.
Only signals both manifests declare are compared. Rates are what each model reports.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

IOU_MIN = 0.5
BEHAVIOURS = ("eating", "drinking", "walking", "mounting")


def iou(a: list[float], b: list[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def pair_tracks(a: list[dict], b: list[dict]) -> list[tuple[dict, dict]]:
    """Best-overlap-first one-to-one pairing."""
    scored = sorted(
        ((iou(x["bbox"], y["bbox"]), i, j) for i, x in enumerate(a) for j, y in enumerate(b)),
        reverse=True,
    )
    used_a: set[int] = set()
    used_b: set[int] = set()
    pairs = []
    for score, i, j in scored:
        if score < IOU_MIN:
            break
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            pairs.append((a[i], b[j]))
    return pairs


def _by_frame(observations: Iterable[dict[str, Any]]) -> dict[tuple[str, int], list[dict]]:
    return {(o["cam_id"], o["frame_seq"]): o["tracks"] for o in observations}


def common_signals(base: dict[str, Any], cand: dict[str, Any]) -> list[str]:
    declared = set(base["capabilities"]) & set(cand["capabilities"])
    return [
        s
        for s in ("detection", "posture", *(f"behaviour.{b}" for b in BEHAVIOURS))
        if s in declared
    ]


def compare(
    baseline_obs: Iterable[dict[str, Any]],
    candidate_obs: Iterable[dict[str, Any]],
    signals: list[str],
) -> list[dict[str, Any]]:
    """Per-signal agreement (`compare_models_result.per_signal`) over the aligned frames."""
    base, cand = _by_frame(baseline_obs), _by_frame(candidate_obs)
    frames = sorted(base.keys() & cand.keys())
    out: list[dict[str, Any]] = []

    if "detection" in signals and frames:
        shares, nb, nc = [], 0, 0
        for f in frames:
            n_pairs = len(pair_tracks(base[f], cand[f]))
            biggest = max(len(base[f]), len(cand[f]))
            shares.append(n_pairs / biggest if biggest else 1.0)
            nb, nc = nb + len(base[f]), nc + len(cand[f])
        out.append(
            {
                "signal": "detection",
                "agreement": _r(sum(shares) / len(shares)),
                "baseline_rate": _r(nb / len(frames)),
                "candidate_rate": _r(nc / len(frames)),
                "n_frames": len(frames),
            }
        )

    pairs_by_frame = {f: pair_tracks(base[f], cand[f]) for f in frames}
    paired_frames = [f for f in frames if pairs_by_frame[f]]
    all_pairs = [p for f in paired_frames for p in pairs_by_frame[f]]

    if "posture" in signals and all_pairs:
        same = sum(x["posture"]["label"] == y["posture"]["label"] for x, y in all_pairs)
        out.append(
            {
                "signal": "posture",
                "agreement": _r(same / len(all_pairs)),
                "baseline_rate": _r(_share(all_pairs, 0, "posture", "lying")),
                "candidate_rate": _r(_share(all_pairs, 1, "posture", "lying")),
                "n_frames": len(paired_frames),
            }
        )

    for label in BEHAVIOURS:
        name = f"behaviour.{label}"
        if name not in signals or not all_pairs:
            continue
        both = sum(
            x["behaviour"]["label"] == label == y["behaviour"]["label"] for x, y in all_pairs
        )
        either = sum(
            label in (x["behaviour"]["label"], y["behaviour"]["label"]) for x, y in all_pairs
        )
        if either:
            out.append(
                {
                    "signal": name,
                    "agreement": _r(both / either),
                    "baseline_rate": _r(_share(all_pairs, 0, "behaviour", label)),
                    "candidate_rate": _r(_share(all_pairs, 1, "behaviour", label)),
                    "n_frames": len(paired_frames),
                }
            )
    return out


def _share(pairs: list[tuple[dict, dict]], side: int, field: str, label: str) -> float:
    return sum(p[side][field]["label"] == label for p in pairs) / len(pairs)


def _r(v: float) -> float:
    return round(v, 4)
