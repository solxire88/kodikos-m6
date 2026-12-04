"""Contract tests: contract examples behave, and what the simulator produces validates.

Validating every message is slow (jsonschema), so every non-read message is validated and
a sample of the high-volume feed-fence reads.
"""

from collections import Counter

import pytest

from barn_contracts import errors
from barn_testkit.contracts import examples

SCHEMAS = [
    "cow.observation.v1",
    "reader.event.v1",
    "sensor.reading.v1",
    "device.status.v1",
    "system.health.v1",
    "sim.truth.v1",
]

VALID = [(s, p, m) for s in SCHEMAS for p, m in examples(s, "valid")]
INVALID = [(s, p, m) for s in SCHEMAS for p, m in examples(s, "invalid")]


@pytest.mark.parametrize(("schema", "path", "msg"), VALID, ids=[p.stem for _, p, _ in VALID])
def test_valid_examples_pass(schema, path, msg):
    assert errors(schema, msg) == []


@pytest.mark.parametrize(("schema", "path", "msg"), INVALID, ids=[p.stem for _, p, _ in INVALID])
def test_invalid_examples_fail(schema, path, msg):
    assert errors(schema, msg) != []


def test_produced_messages_validate(demo):
    _, msgs = demo
    seen: Counter = Counter()
    for i, m in enumerate(msgs):
        schema = m.payload["schema"]
        if schema == "reader.event.v1" and i % 25:
            continue
        seen[schema] += 1
        assert errors(schema, m.payload) == [], (m.topic, m.payload)
    assert set(seen) == set(SCHEMAS), f"not every contract was produced: {seen}"


def test_committed_fixtures_are_fresh_and_valid(tmp_path):
    import filecmp
    import json

    from barnsim.fixtures import FIXTURES, generate

    for path in generate(tmp_path):
        committed = FIXTURES / path.relative_to(tmp_path)
        assert filecmp.cmp(path, committed, shallow=False), (
            f"{committed.name} is stale: run `make -C modules/simulator fixtures`"
        )
    lines = (FIXTURES / "sample-live.jsonl").read_text(encoding="utf-8").splitlines()
    for line in lines:
        msg = json.loads(line)
        assert errors(msg["payload"]["schema"], msg["payload"]) == [], msg
    assert {json.loads(line)["payload"]["schema"] for line in lines} == set(SCHEMAS) - {
        "sim.truth.v1"
    }
