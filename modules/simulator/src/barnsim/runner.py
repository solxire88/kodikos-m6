"""Run modes: backfill (fast), live (real time), demo (backfill then live)."""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from barnsim.engine import Simulator
from barnsim.sinks import Sink

log = logging.getLogger("barnsim")
MODES = ("backfill", "live", "demo")


def run(
    sim: Simulator,
    sink: Sink,
    mode: str,
    *,
    duration: timedelta | None = None,
    wait: bool = True,
    validate: Callable[[dict], list[str]] | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> Counter:
    """Send the mode's messages to the sink. Returns a count per schema.

    backfill: from sim.start to the anchor, as fast as possible.
    live:     from sim.start (build the Simulator with start=anchor) on, real time.
    demo:     backfill, then live; scripted events fire at their offsets from the anchor.

    Pacing is absolute: a message is sent once the wall clock reaches its time, so after a
    slow backfill the stream catches up and then stays current. wait=False never sleeps.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    end = sim.anchor if mode == "backfill" else (sim.anchor + duration if duration else None)
    counts: Counter = Counter()
    last_day, last_at = None, sim.start
    try:
        for msg in sim.messages(end):
            if wait and mode != "backfill" and msg.at >= sim.anchor:
                delay = (msg.at - clock()).total_seconds()
                if delay > 0:
                    sleep(delay)
            if validate is not None:
                problems = validate(msg.payload)
                if problems:
                    raise ValueError(f"invalid {msg.payload['schema']}: {problems[:3]}")
            sink.send(msg)
            counts[msg.payload["schema"]] += 1
            last_at = msg.at
            day = msg.at.date()
            if msg.at < sim.anchor and day != last_day:
                last_day = day
                log.info("backfill %s (%d messages so far)", day, sum(counts.values()))
    finally:
        try:
            for msg in sim.shutdown(last_at):
                sink.send(msg)
                counts[msg.payload["schema"]] += 1
        finally:
            sink.close()
    return counts
