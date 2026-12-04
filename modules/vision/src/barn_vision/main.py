"""Command line. `demo` runs the mock model over a scripted barn and prints the messages.

No broker, video or database is needed: truth positions come from the built-in scenario and
every message goes to stdout as one JSON line (`topic` + `payload`). `--cam-dead-after N` stops
the frames after N so the watchdog's `down` health message can be seen.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_contracts.model_adapter import Frame, Zone
from barn_vision import __version__
from barn_vision.mock_model import MockCowModel
from barn_vision.worker import NO_FRAMES_S, CameraWorker

log = logging.getLogger("barn_vision")

DEMO_ZONES = (
    Zone("feed_alley", ((0.0, 0.0), (1.0, 0.0), (1.0, 0.4), (0.0, 0.4))),
    Zone("lying_area", ((0.0, 0.4), (1.0, 0.4), (1.0, 1.0), (0.0, 1.0))),
)


class PrintPublisher:
    def publish(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None:
        print(json.dumps({"topic": topic, "retain": retain, "payload": payload}))


def demo_truth(frame_seq: int) -> tuple[dict[str, Any], ...]:
    """Two cows: one eating at the feed rail, one lying in the lying area (source: sim)."""

    def position(cow_id: str, bbox: list[float], zone: str, posture: str, behaviour: str) -> dict:
        return {
            "kind": "position",
            "cow_id": cow_id,
            "position": {
                "zone": zone,
                "cam_id": "cam1",
                "bbox": bbox,
                "posture": posture,
                "behaviour": behaviour,
            },
        }

    return (
        position("4102", [0.30, 0.10, 0.45, 0.35], "feed_alley", "standing", "eating"),
        position("4127", [0.55, 0.55, 0.80, 0.75], "lying_area", "lying", "none"),
    )


def run_demo(frames: int, fps: float, seed: int, cam_dead_after: int | None) -> None:
    start = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    worker = CameraWorker(
        site_id="site-dev",
        cam_id="cam1",
        model=MockCowModel(seed=seed),
        publisher=PrintPublisher(),
        zones=DEMO_ZONES,
        started=start,
    )
    worker.model.load()
    for i in range(frames):
        now = start + timedelta(seconds=i / fps)
        if cam_dead_after is None or i < cam_dead_after:
            worker.process(Frame("cam1", i, now, 640, 360, "rgb", b"", source="sim"), demo_truth(i))
        worker.tick(now)
    if cam_dead_after is not None:  # keep ticking until the watchdog notices
        now = start + timedelta(seconds=frames / fps + NO_FRAMES_S + 1)
        worker.tick(now)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-vision")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("demo", help="mock model over a scripted barn, messages to stdout")
    p.add_argument("--frames", type=int, default=10)
    p.add_argument("--fps", type=float, default=2.0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--cam-dead-after", type=int, help="stop frames after this many")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.command == "demo":
        run_demo(args.frames, args.fps, args.seed, args.cam_dead_after)
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
