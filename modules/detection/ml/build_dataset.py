"""Turn one simulated farm (already loaded into Postgres by `barn-ingest --replay`) into a
labelled dataset: one row per cow per 3-hour evaluation point.

    uv run python ml/build_dataset.py --database-url postgres://... --farm farm11 --out ml/data

Features come from `barn_detection.ml.feature_vector`, the same function the live scorer
calls. Labels come from the simulator's ground truth (`sim_truth`), read here only: the
detection service itself never reads `sim_truth` (it has no grant for it). See ml/LABELS.md.

Also written: the three rules' own decisions at each point (`rule_*`), so the notebook can
compare LightGBM with the rules on identical rows, and the list of true episodes.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import psycopg

from barn_detection.config import Settings, load_rules
from barn_detection.ml import FEATURE_NAMES, LABELS, feature_vector
from barn_detection.repository import PgRepository
from barn_detection.rules import holds_persistently
from barn_detection.signals import Signals

# simulator truth state -> label (documented in ml/LABELS.md). calving_soon is a real episode
# the model does not predict: its rows are dropped, not called healthy.
STATE_TO_LABEL = {
    "in_heat": "heat",
    "fever": "illness",
    "mastitis": "illness",
    "lame": "lameness",
    "calving_soon": "other",
}
# When episodes overlap on one cow, the clinically more important label wins.
PRIORITY = ("illness", "lameness", "heat", "other")
RULES = ("possible_heat", "possible_illness", "possible_lameness")
WARMUP_DAYS = 8  # the baseline needs at least 5 earlier days; 8 leaves a margin


def truth_episodes(conn: psycopg.Connection, site_id: str) -> list[dict]:
    """Every sick episode from the simulator's truth, with its exact onset and end."""
    rows = conn.execute(
        "SELECT cow_id, payload->>'state', payload->>'onset_ts', payload->>'expected_end_ts'"
        " FROM sim_truth WHERE site_id = %s AND kind = 'state_change' AND cow_id IS NOT NULL"
        " AND payload->>'state' <> 'healthy' ORDER BY cow_id, 3",
        (site_id,),
    ).fetchall()
    unknown = {r[1] for r in rows} - set(STATE_TO_LABEL)
    if unknown:
        raise SystemExit(f"unknown simulator states {unknown}: extend STATE_TO_LABEL and LABELS.md")
    return [
        {
            "cow_id": cow,
            "label": STATE_TO_LABEL[state],
            "start": datetime.fromisoformat(onset.replace("Z", "+00:00")),
            "end": datetime.fromisoformat(end.replace("Z", "+00:00")),
        }
        for cow, state, onset, end in rows
    ]


def label_at(episodes_by_cow: dict[str, list[dict]], cow: str, ts: datetime) -> str:
    active = {e["label"] for e in episodes_by_cow.get(cow, []) if e["start"] <= ts < e["end"]}
    for label in PRIORITY:
        if label in active:
            return label
    return "healthy"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--farm", required=True, help="name written into the farm column, e.g. farm11")
    ap.add_argument("--out", type=Path, default=Path("ml/data"))
    ap.add_argument("--site-id", default="site-dev")
    args = ap.parse_args()

    settings = Settings(site_id=args.site_id, database_url=args.database_url)
    rules = load_rules(settings.rules_file)
    repo = PgRepository(args.database_url, args.site_id, rules)
    conn = psycopg.connect(args.database_url)
    t_min, t_max = conn.execute(
        "SELECT min(ts), max(ts) FROM reader_event WHERE site_id = %s", (args.site_id,)
    ).fetchone()
    episodes = truth_episodes(conn, args.site_id)
    by_cow: dict[str, list[dict]] = {}
    for e in episodes:
        by_cow.setdefault(e["cow_id"], []).append(e)

    source = repo.site_source()
    day = t_min.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < t_max:
        nxt = min(t_max, day + timedelta(days=1))
        repo.build_features(day, nxt, source)
        repo.commit()
        day = nxt
    print(f"features built {t_min:%F} .. {t_max:%F}")

    sig = Signals(rules, settings.coverage_min)
    sig.load(repo.window_rows(sig.floor(t_min), t_max))
    cows = [c.cow_id for c in repo.cows()]

    start = sig.floor(t_min + timedelta(days=WARMUP_DAYS)) + sig.window
    end = sig.floor(t_max)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.farm}.csv.gz"
    n = 0
    counts = dict.fromkeys(LABELS, 0)
    dropped = 0
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            ["farm", "cow_id", "as_of", "label", *FEATURE_NAMES, *[f"rule_{r}" for r in RULES]]
        )
        as_of = start
        while as_of <= end:
            for cow in cows:
                vec = feature_vector(sig, cow, as_of)
                label = label_at(by_cow, cow, as_of)
                if label == "other":
                    dropped += 1
                    continue
                hits = [
                    int(holds_persistently(sig, r, rules["rules"][r], cow, as_of) is not None)
                    for r in RULES
                ]
                w.writerow(
                    [args.farm, cow, as_of.isoformat(), label]
                    + ["" if math.isnan(v) else f"{v:.5g}" for v in vec]
                    + hits
                )
                counts[label] += 1
                n += 1
            as_of += sig.window
    with (args.out / f"{args.farm}_episodes.json").open("w", encoding="utf-8") as fh:
        json.dump(
            [{**e, "start": e["start"].isoformat(), "end": e["end"].isoformat()} for e in episodes],
            fh,
            indent=1,
        )
    print(
        json.dumps(
            {
                "rows": n,
                "dropped_other": dropped,
                "labels": counts,
                "episodes": len(episodes),
                "file": str(path),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
