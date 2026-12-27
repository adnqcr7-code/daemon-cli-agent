"""tokcount: official-endpoint counting (Adnan's design)."""
import asyncio

import httpx
import pytest

from daemon.tokcount import (TokenCountError, count_tokens,
                             provider_for_model, providers)


def _transport(payload, seen):
    def handler(request):
        seen.append((request.method, str(request.url),
                     request.headers.get("authorization"),
                     request.headers.get("x-api-key")))
        return httpx.Response(200, json=payload)
    return httpx.MockTransport(handler)


def test_provider_detection():
    assert provider_for_model("claude-sonnet-5-6") == "anthropic"
    assert provider_for_model("gpt-5") == "openai"
    assert provider_for_model("gemini-3-pro") == "google"
    assert provider_for_model("grok-4") == "xai"
    assert provider_for_model("kimi-k2") == "moonshot"
    assert provider_for_model("mystery") is None
    assert "bedrock" in providers()


def test_anthropic_exact():
    seen = []
    n = asyncio.run(count_tokens(
        "claude-sonnet-5-6", "Hello world", api_key="k",
        transport=_transport({"input_tokens": 7}, seen)))
    assert n == 7
    assert seen[0][1].endswith("/v1/messages/count_tokens")
    assert seen[0][3] == "k"


def test_openai_exact():
    seen = []
    n = asyncio.run(count_tokens(
        "gpt-5", "hi", api_key="k",
        transport=_transport({"input_tokens": 3}, seen)))
    assert n == 3
    assert seen[0][1].endswith("/v1/responses/input_tokens")
    assert seen[0][2] == "Bearer k"


def test_xai_counts_token_ids():
    n = asyncio.run(count_tokens(
        "grok-4", "hi", api_key="k",
        transport=_transport({"token_ids": [1, 2, 3, 4]}, [])))
    assert n == 4


def test_unknown_provider_and_missing_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(TokenCountError):
        asyncio.run(count_tokens("mystery", "hi"))
    with pytest.raises(TokenCountError, match="ANTHROPIC_API_KEY"):
        asyncio.run(count_tokens("claude-sonnet-5-6", "hi"))
