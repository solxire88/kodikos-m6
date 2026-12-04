"""Shared simulation runs, computed once per test session (deterministic: fixed anchor)."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest

from barnsim.engine import Simulator
from barnsim.messages import Message
from barnsim.scenario import Scenario, load_scenario

ANCHOR = datetime(2026, 12, 4, 8, 0, tzinfo=UTC)
LIVE = timedelta(minutes=20)


def demo_scenario(**changes) -> Scenario:
    return dataclasses.replace(load_scenario("demo"), **({"backfill_days": 2} | changes))


def run_sim(scenario: Scenario, live: timedelta = LIVE) -> tuple[Simulator, list[Message]]:
    sim = Simulator(scenario, ANCHOR)
    return sim, list(sim.messages(ANCHOR + live))


@pytest.fixture(scope="session")
def demo() -> tuple[Simulator, list[Message]]:
    """2-day backfill plus 20 live minutes of the demo scenario."""
    return run_sim(demo_scenario())


@pytest.fixture(scope="session")
def counterfactual() -> tuple[Simulator, list[Message]]:
    """Same scenario and seed without scripted events: what the herd would have done."""
    return run_sim(demo_scenario(events=()))
