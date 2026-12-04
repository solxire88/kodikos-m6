"""Contract tests: inputs and outputs of this module validate against contracts/."""

import pytest

from barn_contracts import errors
from barn_testkit.contracts import examples

SCHEMAS = ["system.health.v1"]

VALID = [(s, p, m) for s in SCHEMAS for p, m in examples(s, "valid")]
INVALID = [(s, p, m) for s in SCHEMAS for p, m in examples(s, "invalid")]


@pytest.mark.parametrize(("schema", "path", "msg"), VALID, ids=[p.stem for _, p, _ in VALID])
def test_valid_examples_pass(schema, path, msg):
    assert errors(schema, msg) == []


@pytest.mark.parametrize(("schema", "path", "msg"), INVALID, ids=[p.stem for _, p, _ in INVALID])
def test_invalid_examples_fail(schema, path, msg):
    assert errors(schema, msg) != []


def test_alert_evidence_fixture_matches_openapi_evidence_item():
    """alert.evidence items written by detection are served as OpenAPI EvidenceItem."""
    import json
    from pathlib import Path

    from barn_contracts.http_models import EvidenceItem

    items = json.loads((Path(__file__).parents[2] / "fixtures" / "alert-evidence.json").read_text())
    for item in items:
        EvidenceItem.model_validate(item)
