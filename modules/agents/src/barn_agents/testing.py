"""Standalone dev mode: a fake LLM and stubbed tools, so no API, orchestrator or Ollama is needed.

`stub_client` serves tool results through `httpx.MockTransport` at the real endpoint paths, so
the real ToolClient (schema checks, allowlists, result validation) runs unchanged.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from barn_agents.llm import LLMUnavailable, Message

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
STUB_BASE_URL = "http://stub.test/api/v1"


class FakeLLM:
    """Scripted responses. An Exception in the script is raised; a callable gets the messages."""

    def __init__(
        self,
        script: str | Exception | Callable[[list[Message]], str] | list[str | Exception],
        model: str = "fake-llm",
    ) -> None:
        self.model = model
        self.calls: list[list[Message]] = []
        self._script = script

    def complete(self, messages: list[Message]) -> str:
        self.calls.append(messages)
        script = self._script
        if callable(script):
            return script(messages)
        step = script.pop(0) if isinstance(script, list) else script
        if isinstance(step, Exception):
            raise step
        return step


def llm_down() -> FakeLLM:
    return FakeLLM(LLMUnavailable("ConnectError"))


def load_scenario(name: str) -> dict[str, Any]:
    """Tool results for one simulated alert: fixtures/scenarios/<name>.json."""
    return json.loads((FIXTURES / "scenarios" / f"{name}.json").read_text("utf-8"))


def stub_client(results: dict[str, Any]) -> httpx.Client:
    """An HTTP client that answers `/agent-tools/<tool>` from `results` (value or callable)."""

    def handler(request: httpx.Request) -> httpx.Response:
        tool = request.url.path.rsplit("/", 1)[-1]
        if tool not in results:
            return httpx.Response(404, json={"key": "error.not_found"})
        value = results[tool]
        if callable(value):
            params = (
                dict(request.url.params) if request.method == "GET" else json.loads(request.content)
            )
            value = value(params)
        return httpx.Response(200, json=value)

    return httpx.Client(transport=httpx.MockTransport(handler), base_url=STUB_BASE_URL)
