"""Tool client generated from contracts/agent-tools/tools.schema.json.

Every call is checked twice before it leaves the process: the call document must validate
against the schema (its `oneOf` branches encode which agent may call which tool with which
params), and the tool must list this agent in the registry (`x-tools`). Results are checked
against the tool's `result` schema. There is no free-form SQL and no free-form params.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx
from jsonschema import Draft202012Validator, FormatChecker

from barn_contracts import errors, load_schema

TOOLS_SCHEMA = "tools"


class ToolError(Exception):
    """A tool call was refused or failed. `key` is a message key, never English text."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key = key
        self.detail = detail


@dataclass
class ToolCall:
    """One call as logged in agent_run.tool_calls: params and source ids, never result text."""

    tool: str
    params: dict[str, Any]
    ok: bool
    error: str | None = None
    sources: list[dict[str, Any]] = field(default_factory=list)
    ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "params": self.params,
            "ok": self.ok,
            "error": self.error,
            "sources": self.sources,
            "ms": self.ms,
        }


def _registry() -> dict[str, dict[str, Any]]:
    return {t["name"]: t for t in load_schema(TOOLS_SCHEMA)["x-tools"]}


def _result_validator(tool: dict[str, Any]) -> Draft202012Validator:
    schema = load_schema(TOOLS_SCHEMA)
    ref = tool["result"].removeprefix("#/$defs/")
    wrapper = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{ref}"}
    return Draft202012Validator(wrapper, format_checker=FormatChecker())


def collect_sources(node: Any) -> list[dict[str, Any]]:
    """Every `source` ref found in a tool result, in order, without duplicates."""
    found: list[dict[str, Any]] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            src = value.get("source")
            if isinstance(src, dict) and "type" in src and "id" in src and src not in found:
                found.append(src)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(node)
    return found


def _query(params: dict[str, Any]) -> dict[str, str]:
    return {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in params.items()}


class ToolClient:
    """Calls the tools one agent may use. `providers` maps provider name to an HTTP client."""

    def __init__(self, agent: str, providers: dict[str, httpx.Client]) -> None:
        self.agent = agent
        self._providers = providers
        self._registry = _registry()
        self.calls: list[ToolCall] = []

    def call(self, tool: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = params or {}
        record = ToolCall(tool=tool, params=params, ok=False)
        self.calls.append(record)  # refused calls are logged too
        started = time.monotonic()
        try:
            result = self._call(tool, params)
        except ToolError as err:
            record.error = err.key
            raise
        finally:
            record.ms = int((time.monotonic() - started) * 1000)
        record.ok = True
        record.sources = collect_sources(result)
        return result

    def _call(self, tool: str, params: dict[str, Any]) -> dict[str, Any]:
        entry = self._registry.get(tool)
        if entry is None:
            raise ToolError("tool.unknown", tool)
        if self.agent not in entry["agents"]:
            raise ToolError("tool.not_allowed", f"{self.agent} may not call {tool}")
        problems = errors(TOOLS_SCHEMA, {"agent": self.agent, "tool": tool, "params": params})
        if problems:
            raise ToolError("tool.invalid_params", problems[0])
        client = self._providers.get(entry["provider"])
        if client is None or not entry["endpoint"]:
            raise ToolError("tool.unavailable", entry["provider"])

        method, path = entry["endpoint"].split(" ", 1)
        try:
            if method == "GET":
                res = client.get(path, params=_query(params))
            else:
                res = client.post(path, json=params)
            res.raise_for_status()
            result = res.json()
        except (httpx.HTTPError, ValueError) as err:
            raise ToolError("tool.unavailable", type(err).__name__) from err

        bad = next(iter(_result_validator(entry).iter_errors(result)), None)
        if bad is not None:
            where = "/".join(map(str, bad.absolute_path)) or "<root>"
            raise ToolError("tool.invalid_result", f"{where}: {bad.message}")
        return result
