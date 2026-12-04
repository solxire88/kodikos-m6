"""Access to contracts/examples for contract tests."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any, Literal


@cache
def repo_root() -> Path:
    """Find the monorepo root (the folder that contains contracts/)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "contracts" / "README.md").is_file():
            return parent
    raise RuntimeError("could not locate repo root containing contracts/")


def examples(
    schema: str, kind: Literal["valid", "invalid"] = "valid"
) -> list[tuple[Path, dict[str, Any]]]:
    """Return (path, payload) for contracts/examples/<kind>/<schema>__*.json, sorted by name."""
    folder = repo_root() / "contracts" / "examples" / kind
    files = sorted(folder.glob(f"{schema}__*.json"))
    if not files:
        raise FileNotFoundError(f"no {kind} examples for schema {schema!r} in {folder}")
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in files]
