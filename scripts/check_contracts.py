#!/usr/bin/env python3
"""Validate everything under contracts/.

Checks:
  1. Every *.schema.json is a valid JSON Schema 2020-12 and every $ref resolves.
  2. Every examples/valid/<schema>__<case>.json passes; every examples/invalid/* fails.
  3. Every message schema has at least one valid and one invalid example.
  4. agent-tools: x-tools registry and oneOf allowlist agree.
  5. Every MQTT message schema appears in mqtt/topics.md.
  6. http/openapi.yaml is a valid OpenAPI 3.1 document.

Usage: uv run --project scripts python scripts/check_contracts.py [--contracts DIR]
Exit code 0 on success, 1 on any failure.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
from openapi_spec_validator import validate as validate_openapi
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parent.parent
NOT_MESSAGES = {"common.v1"}  # shared definitions, no examples expected

failures: list[str] = []


def fail(msg: str) -> None:
    failures.append(msg)
    print(f"  FAIL {msg}")


def ok(msg: str) -> None:
    print(f"  ok   {msg}")


def stem(path: Path) -> str:
    return path.name.removesuffix(".schema.json")


def load_schemas(contracts: Path) -> dict[str, tuple[Path, dict[str, Any]]]:
    out: dict[str, tuple[Path, dict[str, Any]]] = {}
    for p in sorted(contracts.rglob("*.schema.json")):
        out[stem(p)] = (p, json.loads(p.read_text(encoding="utf-8")))
    return out


def build_registry(schemas: dict[str, tuple[Path, dict[str, Any]]]) -> Registry:
    resources = []
    for _, (path, schema) in schemas.items():
        sid = schema.get("$id")
        if not sid:
            fail(f"{path.relative_to(ROOT)}: missing $id")
            continue
        resources.append((sid, Resource.from_contents(schema, default_specification=DRAFT202012)))
    return Registry().with_resources(resources)


def iter_refs(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str):
                yield v
            else:
                yield from iter_refs(v)
    elif isinstance(node, list):
        for v in node:
            yield from iter_refs(v)


def check_schemas(schemas: dict[str, tuple[Path, dict[str, Any]]], registry: Registry) -> None:
    print("schemas")
    for name, (path, schema) in schemas.items():
        rel = path.relative_to(ROOT)
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as e:
            fail(f"{rel}: invalid JSON Schema: {e.message}")
            continue
        if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
            fail(f"{rel}: $schema must be 2020-12")
        resolver = registry.resolver(base_uri=schema["$id"])
        bad = []
        for ref in iter_refs(schema):
            try:
                resolver.lookup(ref)
            except Exception:  # noqa: BLE001 - report any resolution failure
                bad.append(ref)
        if bad:
            fail(f"{rel}: unresolved $ref {sorted(set(bad))}")
        else:
            ok(str(rel))


def check_examples(
    contracts: Path, schemas: dict[str, tuple[Path, dict[str, Any]]], registry: Registry
) -> None:
    print("examples")
    seen: dict[str, set[str]] = {}
    for kind in ("valid", "invalid"):
        for ex in sorted((contracts / "examples" / kind).glob("*.json")):
            rel = ex.relative_to(ROOT)
            if "__" not in ex.stem:
                fail(f"{rel}: name must be <schema>__<case>.json")
                continue
            schema_name = ex.stem.split("__", 1)[0]
            if schema_name not in schemas:
                fail(f"{rel}: no schema named {schema_name}")
                continue
            seen.setdefault(schema_name, set()).add(kind)
            _, schema = schemas[schema_name]
            validator = Draft202012Validator(
                schema, registry=registry, format_checker=FormatChecker()
            )
            instance = json.loads(ex.read_text(encoding="utf-8"))
            errors = list(validator.iter_errors(instance))
            if kind == "valid" and errors:
                fail(f"{rel}: should pass but fails: {errors[0].message}")
            elif kind == "invalid" and not errors:
                fail(f"{rel}: should fail but passes")
            else:
                ok(f"{rel} ({kind})")
    for name in schemas:
        if name in NOT_MESSAGES:
            continue
        kinds = seen.get(name, set())
        for kind in ("valid", "invalid"):
            if kind not in kinds:
                fail(f"schema {name} has no examples/{kind}/{name}__*.json")


def check_tools(schemas: dict[str, tuple[Path, dict[str, Any]]]) -> None:
    print("agent-tools")
    before = len(failures)
    if "tools" not in schemas:
        fail("agent-tools/tools.schema.json missing")
        return
    _, schema = schemas["tools"]
    registry_entries = {t["name"]: t for t in schema.get("x-tools", [])}
    branches: dict[str, set[str]] = {}
    for branch in schema.get("oneOf", []):
        props = branch["properties"]
        branches[props["tool"]["const"]] = set(props["agent"]["enum"])
    if set(registry_entries) != set(branches):
        fail(f"x-tools and oneOf disagree: {sorted(set(registry_entries) ^ set(branches))}")
    defs = schema.get("$defs", {})
    for name, entry in registry_entries.items():
        if name in branches and set(entry["agents"]) != branches[name]:
            fail(f"tool {name}: x-tools agents {entry['agents']} != oneOf {sorted(branches[name])}")
        for key in ("params", "result"):
            ref = entry[key]
            if not ref.startswith("#/$defs/") or ref.removeprefix("#/$defs/") not in defs:
                fail(f"tool {name}: {key} ref {ref} not in $defs")
    sup_tools = [t for t, a in branches.items() if "supervisor" in a]
    if sup_tools != ["delegate"]:
        fail(f"supervisor may only delegate, has {sup_tools}")
    if len(failures) == before:
        ok(f"{len(registry_entries)} tools consistent")


def check_topics(contracts: Path, schemas: dict[str, tuple[Path, dict[str, Any]]]) -> None:
    print("topics")
    text = (contracts / "mqtt" / "topics.md").read_text(encoding="utf-8")
    mqtt_dir = contracts / "mqtt" / "schemas"
    for name, (path, _) in schemas.items():
        if path.parent == mqtt_dir and name not in NOT_MESSAGES:
            if f"`{name}`" in text:
                ok(f"{name} in topics.md")
            else:
                fail(f"{name} not listed in mqtt/topics.md")


def check_openapi(contracts: Path) -> None:
    print("openapi")
    path = contracts / "http" / "openapi.yaml"
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        validate_openapi(spec)
    except Exception as e:  # noqa: BLE001
        fail(f"{path.relative_to(ROOT)}: {str(e).splitlines()[0]}")
        return
    if not str(spec.get("openapi", "")).startswith("3.1"):
        fail("openapi.yaml must be OpenAPI 3.1")
    op_ids = [
        op.get("operationId")
        for item in spec["paths"].values()
        for method, op in item.items()
        if method in {"get", "post", "put", "patch", "delete"}
    ]
    missing = [i for i in op_ids if not i]
    dupes = {i for i in op_ids if i and op_ids.count(i) > 1}
    if missing:
        fail(f"openapi: {len(missing)} operations without operationId")
    if dupes:
        fail(f"openapi: duplicate operationId {sorted(dupes)}")
    if not missing and not dupes:
        ok(f"{path.relative_to(ROOT)} ({len(op_ids)} operations)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contracts", type=Path, default=ROOT / "contracts")
    args = ap.parse_args()
    contracts: Path = args.contracts.resolve()

    schemas = load_schemas(contracts)
    registry = build_registry(schemas)
    check_schemas(schemas, registry)
    check_examples(contracts, schemas, registry)
    check_tools(schemas)
    check_topics(contracts, schemas)
    check_openapi(contracts)

    if failures:
        print(f"\ncontracts-check: {len(failures)} failure(s)")
        return 1
    print("\ncontracts-check: all good")
    return 0


if __name__ == "__main__":
    sys.exit(main())
