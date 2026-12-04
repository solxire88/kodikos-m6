"""LLM client over an OpenAI-compatible endpoint (Ollama, llama.cpp, a cloud endpoint).

Configured by LLM_BASE_URL, LLM_MODEL and LLM_API_KEY. The agent layer only needs plain text
back, so there is one method. `barn_agents.testing.FakeLLM` implements the same protocol.
"""

from __future__ import annotations

import os
from typing import Protocol

import httpx

Message = dict[str, str]  # {"role": "system" | "user" | "assistant", "content": str}


class LLMUnavailable(Exception):
    """The endpoint is down, too slow, or answered with something unusable."""


class LLM(Protocol):
    model: str

    def complete(self, messages: list[Message]) -> str: ...


class OpenAICompatibleLLM:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "not-needed",
        timeout_s: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self._client = client or httpx.Client(timeout=timeout_s)
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"}

    @classmethod
    def from_env(cls) -> OpenAICompatibleLLM:
        return cls(
            base_url=os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1"),
            model=os.environ.get("LLM_MODEL", "qwen2.5:7b-instruct"),
            api_key=os.environ.get("LLM_API_KEY", "not-needed"),
        )

    def complete(self, messages: list[Message]) -> str:
        body = {"model": self.model, "messages": messages, "temperature": 0}
        try:
            res = self._client.post(self._url, json=body, headers=self._headers)
            res.raise_for_status()
            text = res.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as err:
            raise LLMUnavailable(type(err).__name__) from err
        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailable("empty_response")
        return text.strip()
