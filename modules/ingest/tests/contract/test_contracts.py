"""Contract tests: inputs and outputs of this module validate against contracts/."""

import json

import pytest

from barn_contracts import errors
from barn_ingest.validation import Accepted, Rejected, parse
from barn_testkit.contracts import examples
from tests.helpers import pipeline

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


# ------------------------------------------------------------------ ingest's own validation
def topic_for(schema: str, msg: dict) -> str:
    site = msg.get("site_id", "site-dev")
    return {
        "cow.observation.v1": lambda: f"barn/{site}/cam/{msg.get('cam_id')}/obs/v1",
        "reader.event.v1": lambda: f"barn/{site}/reader/{msg.get('reader_id')}/read/v1",
        "sensor.reading.v1": lambda: f"barn/{site}/device/{msg.get('device_id')}/reading/v1",
        "device.status.v1": lambda: (
            f"barn/{site}/{'reader' if msg.get('device_kind') == 'reader' else 'device'}"
            f"/{msg.get('device_id')}/status/v1"
        ),
        "system.health.v1": lambda: f"barn/{site}/health/{msg.get('component')}/v1",
        "sim.truth.v1": lambda: f"barn/{site}/sim/truth/v1",
    }[schema]()


@pytest.mark.parametrize(("schema", "path", "msg"), VALID, ids=[p.stem for _, p, _ in VALID])
def test_ingest_accepts_every_valid_example(schema, path, msg):
    result = parse(topic_for(schema, msg), json.dumps(msg).encode(), msg["site_id"])
    assert isinstance(result, Accepted), result


@pytest.mark.parametrize(("schema", "path", "msg"), INVALID, ids=[p.stem for _, p, _ in INVALID])
def test_ingest_rejects_every_invalid_example(schema, path, msg):
    """The fast pydantic path must be as strict as JSON Schema."""
    site = msg.get("site_id") if isinstance(msg.get("site_id"), str) else "site-dev"
    result = parse(topic_for(schema, msg), json.dumps(msg).encode(), site)
    assert isinstance(result, Rejected)


def test_ingest_health_output_validates():
    ing, _ = pipeline()
    ing.mqtt_ok = False
    ing.db_ok = False
    ing.monitor.skewed["cam1"] = 9000
    assert errors("system.health.v1", ing.health()) == []
