"""Turn one MQTT message into a validated payload, or a rejection with a reason.

Checks, in order: JSON, topic shape (contracts/mqtt/topics.md), schema named by the topic,
site, topic IDs equal payload IDs, then the schema itself. High-volume schemas use the
generated pydantic models in strict JSON mode (~4 µs); the rest use full JSON Schema.
tests/contract checks both agree with every contract example.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from barn_contracts import errors as schema_errors
from barn_contracts.mqtt.cow_observation_v1 import CowObservationV1
from barn_contracts.mqtt.reader_event_v1 import ReaderEventV1
from barn_contracts.mqtt.sensor_reading_v1 import SensorReadingV1

_TOPIC = re.compile(
    r"^barn/(?P<site>[^/]+)/(?:"
    r"cam/(?P<cam>[^/]+)/obs"
    r"|reader/(?P<reader>[^/]+)/(?P<reader_what>read|status)"
    r"|device/(?P<device>[^/]+)/(?P<device_what>reading|status)"
    r"|health/(?P<component>[^/]+)"
    r"|sim/truth"
    r")/v1$"
)
# common.v1#/$defs/ts. Pydantic accepts any offset, so the fast path checks the shape too.
TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$")
FAST_MODELS: dict[str, type[BaseModel]] = {
    "reader.event.v1": ReaderEventV1,
    "sensor.reading.v1": SensorReadingV1,
    "cow.observation.v1": CowObservationV1,
}


@dataclass(frozen=True)
class Accepted:
    schema: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class Rejected:
    reason: str  # bad_json | unknown_topic | schema_mismatch | unknown_site | id_mismatch | invalid
    detail: str = ""


def _expected(m: re.Match) -> tuple[str, str | None, str | None]:
    """(schema, payload id field, id value from topic) for a matched topic."""
    if m["cam"]:
        return "cow.observation.v1", "cam_id", m["cam"]
    if m["reader"]:
        if m["reader_what"] == "read":
            return "reader.event.v1", "reader_id", m["reader"]
        return "device.status.v1", "device_id", m["reader"]
    if m["device"]:
        if m["device_what"] == "reading":
            return "sensor.reading.v1", "device_id", m["device"]
        return "device.status.v1", "device_id", m["device"]
    if m["component"]:
        return "system.health.v1", "component", m["component"]
    return "sim.truth.v1", None, None


def parse(topic: str, raw: bytes, site_id: str) -> Accepted | Rejected:
    m = _TOPIC.match(topic)
    if not m:
        return Rejected("unknown_topic", topic)
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        return Rejected("bad_json", str(exc)[:200])
    if not isinstance(payload, dict):
        return Rejected("bad_json", "payload is not an object")
    schema, id_field, id_value = _expected(m)
    if payload.get("schema") != schema:
        return Rejected("schema_mismatch", f"topic wants {schema}, got {payload.get('schema')!r}")
    if m["site"] != site_id or payload.get("site_id") != site_id:
        return Rejected("unknown_site", f"{m['site']}/{payload.get('site_id')}")
    if id_field is not None and payload.get(id_field) != id_value:
        return Rejected("id_mismatch", f"{id_field}={payload.get(id_field)!r} on {topic}")
    model = FAST_MODELS.get(schema)
    if model is not None:
        try:
            model.model_validate_json(raw, strict=True)
        except ValidationError as exc:
            return Rejected("invalid", str(exc.errors()[0])[:300])
        if not TS.match(str(payload.get("ts", ""))):
            return Rejected("invalid", "ts must be UTC with a trailing Z")
    else:
        problems = schema_errors(schema, payload)
        if problems:
            return Rejected("invalid", problems[0][:300])
    return Accepted(schema, payload)
