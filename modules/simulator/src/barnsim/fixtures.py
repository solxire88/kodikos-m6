"""Regenerate the committed fixtures: herd CSVs and a short replayable message sample.

fixtures/records/*.csv     herd and records for POST /imports/records
fixtures/sample-live.jsonl four live minutes at the morning milking (quiet scenario):
                           feed and gate reads, camera frames, heartbeats, wearables

Usage (from modules/simulator): uv run python -m barnsim.fixtures [--check]
"""

from __future__ import annotations

import argparse
import filecmp
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from barnsim.engine import Simulator
from barnsim.herd import build_herd
from barnsim.records import export_records
from barnsim.runner import run
from barnsim.scenario import load_scenario
from barnsim.sinks import JsonlSink

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
SAMPLE_ANCHOR = datetime(2026, 12, 4, 4, 13, tzinfo=UTC)  # 05:13 local: milking, feeding


def generate(out: Path) -> list[Path]:
    sc = load_scenario("quiet")
    paths = export_records(build_herd(sc.herd_size, sc.herd_seed), out / "records", seed=sc.seed)
    sample = out / "sample-live.jsonl"
    sim = Simulator(sc, SAMPLE_ANCHOR, start=SAMPLE_ANCHOR, warmup=timedelta(hours=2))
    run(sim, JsonlSink(sample), "live", duration=timedelta(minutes=4), wait=False)
    return [*paths, sample]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if fixtures/ is stale")
    args = parser.parse_args()
    if not args.check:
        for path in generate(FIXTURES):
            print(f"wrote {path.relative_to(FIXTURES.parent)}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        stale = [
            str(p.relative_to(tmp))
            for p in generate(Path(tmp))
            if not filecmp.cmp(p, FIXTURES / p.relative_to(tmp), shallow=False)
        ]
    if stale:
        print(f"stale fixtures: {', '.join(stale)} (run `make -C modules/simulator fixtures`)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
