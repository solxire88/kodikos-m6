"""Herd and records CSV export for `POST /imports/records?kind=cows|tags|repro|health`.

The OpenAPI contract fixes the four kinds but not the columns yet; the columns below mirror
the DB tables (contracts/db) and are documented in this module's README until a contract
change adds them to contracts/http/openapi.yaml.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from barnsim.herd import SimCow

COLUMNS = {
    "cows": ["farm_number", "name", "breed", "birth_date", "sex", "status", "group"],
    "tags": ["farm_number", "tag_id", "tag_type", "valid_from"],
    "repro": ["farm_number", "kind", "event_date", "sire", "result"],
    "health": ["farm_number", "kind", "event_date", "diagnosis", "treatment", "score", "notes"],
}
TAGS_VALID_FROM = "2026-01-01"
RECORDS_UNTIL = date(2026, 12, 3)  # sample_herd reference date minus one day
GROUPS = {"lactating": "Lactating", "dry": "Dry", "heifer": "Heifers"}
SIRES = ("HOL-ARTHUR", "MON-BRAVO", "FLE-CASPER")
TREATMENTS = (
    ("treatment", "mastitis", "intramammary antibiotic"),
    ("treatment", "metritis", "systemic antibiotic"),
    ("hoof_trim", None, None),
    ("vaccination", None, "BVD booster"),
    ("bcs", None, None),
    ("lameness_score", None, None),
)


def _rows(herd: list[SimCow], seed: int) -> dict[str, list[dict]]:
    rows: dict[str, list[dict]] = {k: [] for k in COLUMNS}
    for cow in herd:
        rng = random.Random(f"records:{seed}:{cow.cow_id}")
        rows["cows"].append(
            {
                "farm_number": cow.farm_number,
                "name": cow.name,
                "breed": cow.breed,
                "birth_date": cow.birth_date.isoformat(),
                "sex": "female",
                "status": cow.status,
                "group": GROUPS.get(cow.status, ""),
            }
        )
        rows["tags"].append(
            {
                "farm_number": cow.farm_number,
                "tag_id": cow.tag_id,
                "tag_type": "uhf_epc",
                "valid_from": TAGS_VALID_FROM,
            }
        )
        for e in cow.repro_events:
            rows["repro"].append(
                {
                    "farm_number": cow.farm_number,
                    "kind": e["kind"],
                    "event_date": e["event_date"],
                    "sire": rng.choice(SIRES) if e["kind"] == "insemination" else "",
                    "result": "",
                }
            )
        if cow.last_calving is not None:
            for _ in range(rng.choice((0, 0, 1, 1, 2))):
                kind, diagnosis, treatment = rng.choice(TREATMENTS)
                latest = min(120, (RECORDS_UNTIL - cow.last_calving).days)
                if latest < 3:
                    break
                day = cow.last_calving + timedelta(days=rng.randint(3, latest))
                score = ""
                if kind == "bcs":
                    score = str(rng.choice((2.5, 2.75, 3.0, 3.25, 3.5)))
                elif kind == "lameness_score":
                    score = str(rng.randint(1, 3))
                rows["health"].append(
                    {
                        "farm_number": cow.farm_number,
                        "kind": kind,
                        "event_date": day.isoformat(),
                        "diagnosis": diagnosis or "",
                        "treatment": treatment or "",
                        "score": score,
                        "notes": "",
                    }
                )
    return rows


def export_records(herd: list[SimCow], out_dir: str | Path, seed: int = 42) -> list[Path]:
    """Write cows.csv, tags.csv, repro.csv and health.csv (UTF-8, header row). Simulated."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for kind, rows in _rows(herd, seed).items():
        path = out / f"{kind}.csv"
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNS[kind])
            writer.writeheader()
            writer.writerows(rows)
        written.append(path)
    return written
