import json

import httpx
import pytest

from barn_agents.llm import LLMUnavailable, OpenAICompatibleLLM

MESSAGES = [{"role": "user", "content": "hi"}]


def llm(handler) -> OpenAICompatibleLLM:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatibleLLM("http://llm.test/v1/", "m1", api_key="k", client=client)


def test_posts_a_chat_completion_and_returns_the_text():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "  hello \n"}}]})

    assert llm(handler).complete(MESSAGES) == "hello"
    assert seen["url"] == "http://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer k"
    assert seen["body"] == {"model": "m1", "messages": MESSAGES, "temperature": 0}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
    ],
)
def test_bad_answers_mean_unavailable(response):
    with pytest.raises(LLMUnavailable):
        llm(lambda _: response).complete(MESSAGES)


def test_connection_errors_mean_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(LLMUnavailable):
        llm(handler).complete(MESSAGES)


def test_from_env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://x/v1")
    monkeypatch.setenv("LLM_MODEL", "tiny")
    assert OpenAICompatibleLLM.from_env().model == "tiny"
