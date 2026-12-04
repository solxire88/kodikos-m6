"""Contract tests: inputs and outputs of this module validate against contracts/."""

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
