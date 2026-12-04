"""Tool API for Model Ops: plain WSGI, no web framework, endpoints from `tools.schema.json`.

`GET|POST /tools/<tool>` for the tools whose provider is `orchestrator`. A request carries an
`X-Agent-Token`; the token names the agent, and the call is checked against the contract's
`oneOf` branches (which agent may call which tool with which params) exactly like the agent's
own client does. Errors carry a message key: 401 token, 403 tool not allowed, 404 unknown tool
or model, 409 refused change, 422 bad params.
"""

from __future__ import annotations

import ast
import hmac
import json
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import parse_qsl

from barn_contracts import errors, load_schema
from barn_orchestrator.registry import RegistryError
from barn_orchestrator.service import Orchestrator

STATUS = {
    200: "200 OK",
    401: "401 Unauthorized",
    403: "403 Forbidden",
    404: "404 Not Found",
    409: "409 Conflict",
    422: "422 Unprocessable Entity",
    405: "405 Method Not Allowed",
}


def _tool_table() -> dict[str, dict[str, Any]]:
    return {
        t["name"]: t for t in load_schema("tools")["x-tools"] if t["provider"] == "orchestrator"
    }


def _literal(value: str) -> Any:
    """A query value: JSON first, then a Python literal (the agents' client sends dict repr)."""
    try:
        return json.loads(value)
    except ValueError:
        pass
    try:
        return ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return value


def make_app(
    orch: Orchestrator, tokens: dict[str, str]
) -> Callable[[dict[str, Any], Callable[..., Any]], Iterable[bytes]]:
    """`tokens` maps a secret token to the agent name it stands for."""
    table = _tool_table()
    handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
        "list_models": orch.list_models,
        "model_health": orch.model_health,
        "compare_models": orch.compare_models,
        "run_replay_check": orch.run_replay_check,
    }

    def reply(start: Callable[..., Any], code: int, body: dict[str, Any]) -> list[bytes]:
        data = json.dumps(body).encode()
        start(
            STATUS[code], [("Content-Type", "application/json"), ("Content-Length", str(len(data)))]
        )
        return [data]

    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        agent = next(
            (
                a
                for t, a in tokens.items()
                if hmac.compare_digest(t, environ.get("HTTP_X_AGENT_TOKEN", ""))
            ),
            None,
        )
        if agent is None:
            return reply(start_response, 401, {"key": "auth.token_invalid"})
        path = environ.get("PATH_INFO", "")
        name = path.removeprefix("/tools/") if path.startswith("/tools/") else ""
        entry = table.get(name)
        if entry is None:
            return reply(start_response, 404, {"key": "tool.unknown"})
        method, _ = entry["endpoint"].split(" ", 1)
        if environ["REQUEST_METHOD"] != method:
            return reply(start_response, 405, {"key": "http.method_not_allowed"})
        if agent not in entry["agents"]:
            return reply(start_response, 403, {"key": "tool.not_allowed"})

        if method == "GET":
            params = {k: _literal(v) for k, v in parse_qsl(environ.get("QUERY_STRING", ""))}
        else:
            size = int(environ.get("CONTENT_LENGTH") or 0)
            try:
                params = json.loads(environ["wsgi.input"].read(size) or b"{}")
            except ValueError:
                return reply(start_response, 422, {"key": "tool.invalid_params", "detail": "json"})
        problems = errors("tools", {"agent": agent, "tool": name, "params": params})
        if problems:
            return reply(start_response, 422, {"key": "tool.invalid_params", "detail": problems[0]})
        try:
            with orch.lock:  # the approval listener applies proposals from another thread
                if name == "create_proposal":
                    body = orch.create_proposal(params, agent)
                else:
                    body = handlers[name](params)
        except RegistryError as err:
            code = 404 if err.key == "model.unknown" else 409
            return reply(start_response, code, {"key": err.key, "detail": err.detail})
        return reply(start_response, 200, body)

    return app
