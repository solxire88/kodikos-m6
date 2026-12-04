"""Contract tests: inputs and outputs of this module validate against contracts/."""

import pytest

from barn_contracts import errors
from barn_testkit.contracts import examples

SCHEMA = "system.health.v1"  # TODO: the schemas this module consumes or produces


@pytest.mark.parametrize(("path", "msg"), examples(SCHEMA), ids=lambda v: getattr(v, "stem", ""))
def test_valid_examples_pass(path, msg):
    assert errors(SCHEMA, msg) == []
