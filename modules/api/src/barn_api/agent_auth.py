"""Agent tool callers: a per-agent token in `X-Agent-Token`, checked against the tool allowlist.

The allowlist is read from `contracts/agent-tools/tools.schema.json` (`x-tools`, provider
`api`), so the contract stays the single source of truth for which agent may call which tool.
"""

from __future__ import annotations

import hmac
import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources

from fastapi import Request

from barn_api.errors import ApiError


def _load_allowlist() -> dict[str, frozenset[str]]:
    raw = resources.files("barn_contracts").joinpath("schemas/tools.schema.json").read_text("utf-8")
    return {
        t["name"]: frozenset(t["agents"])
        for t in json.loads(raw)["x-tools"]
        if t["provider"] == "api"
    }


ALLOWED = _load_allowlist()


@dataclass(frozen=True)
class AgentCaller:
    name: str
    site_id: str


def agent_name(request: Request) -> str:
    """The agent a valid token belongs to. Checked before any database work."""
    tokens: dict[str, str] = request.app.state.settings.agent_tokens
    if not tokens:
        raise ApiError(503, "error.agent.tools_disabled")
    given = request.headers.get("x-agent-token", "")
    found: str | None = None
    for token, name in tokens.items():  # no early exit: every token costs the same
        if hmac.compare_digest(token.encode(), given.encode()):
            found = name
    if found is None:
        raise ApiError(401, "error.agent.invalid_token")
    return found


def agent_for_tool(tool: str) -> Callable[[Request], AgentCaller]:
    """Dependency: the calling agent, or 401 / 403 when it may not call `tool`."""
    allowed = ALLOWED[tool]

    def dependency(request: Request) -> AgentCaller:
        name = agent_name(request)
        if name not in allowed:
            raise ApiError(403, "error.agent.tool_not_allowed", {"tool": tool})
        return AgentCaller(name, request.app.state.settings.site_id)

    return dependency
