"""Exact input-token counts from official provider APIs.

Design by Adnan (tokcount, 2026-12-26): never guess with a local
tokenizer when the provider publishes a counting endpoint. DAEMON's
chars/4 heuristic stays for budgeting; this is the ground truth for
`daemon tokens` and calibration.

Providers: openai, anthropic, google, xai, cohere, moonshot
(estimate endpoint), bedrock (optional boto3).
Keys come from the usual env vars or an explicit api_key argument.
"""
from __future__ import annotations

import os

import httpx

from .http_client import async_client

__all__ = ["count_tokens", "list_models", "providers",
           "provider_for_model", "TokenCountError"]


class TokenCountError(Exception):
    pass


def _key(env: str, api_key: str | None) -> str:
    value = api_key or os.getenv(env)
    if not value:
        raise TokenCountError(f"Set the {env} environment variable")
    return value


async def _call(method: str, url: str, headers: dict,
                transport: httpx.AsyncBaseTransport | None = None,
                **kwargs) -> dict:
    async with async_client(timeout=30, transport=transport) as client:
        response = await client.request(method, url, headers=headers,
                                        **kwargs)
    if response.status_code >= 400:
        raise TokenCountError(
            f"HTTP {response.status_code}: {response.text[:500]}")
    return response.json()


def _bearer(env: str, api_key: str | None) -> dict:
    return {"Authorization": f"Bearer {_key(env, api_key)}"}


def _anthropic(api_key: str | None) -> dict:
    return {"x-api-key": _key("ANTHROPIC_API_KEY", api_key),
            "anthropic-version": "2023-06-01"}


def _google(api_key: str | None) -> dict:
    return {"x-goog-api-key": _key("GEMINI_API_KEY", api_key)}


GEMINI = "https://generativelanguage.googleapis.com/v1beta"


async def _count_openai(model, text, api_key, transport):
    data = await _call(
        "POST", "https://api.openai.com/v1/responses/input_tokens",
        _bearer("OPENAI_API_KEY", api_key), transport=transport,
        json={"model": model, "input": text})
    return data["input_tokens"]


async def _count_claude(model, text, api_key, transport):
    body = {"model": model,
            "messages": [{"role": "user", "content": text}]}
    data = await _call(
        "POST", "https://api.anthropic.com/v1/messages/count_tokens",
        _anthropic(api_key), transport=transport, json=body)
    return data["input_tokens"]


async def _count_gemini(model, text, api_key, transport):
    body = {"contents": [{"parts": [{"text": text}]}]}
    data = await _call("POST", f"{GEMINI}/models/{model}:countTokens",
                       _google(api_key), transport=transport, json=body)
    return data["totalTokens"]


async def _count_xai(model, text, api_key, transport):
    data = await _call("POST", "https://api.x.ai/v1/tokenize-text",
                       _bearer("XAI_API_KEY", api_key),
                       transport=transport,
                       json={"model": model, "text": text})
    return len(data["token_ids"])


async def _count_cohere(model, text, api_key, transport):
    data = await _call("POST", "https://api.cohere.com/v1/tokenize",
                       _bearer("COHERE_API_KEY", api_key),
                       transport=transport,
                       json={"model": model, "text": text})
    return len(data["tokens"])


async def _count_moonshot(model, text, api_key, transport):
    body = {"model": model,
            "messages": [{"role": "user", "content": text}]}
    data = await _call(
        "POST", "https://api.moonshot.ai/v1/tokenizers/estimate-token-count",
        _bearer("MOONSHOT_API_KEY", api_key), transport=transport,
        json=body)
    return data["data"]["total_tokens"]


async def _count_bedrock(model, text, api_key, transport):
    try:
        import boto3
    except ImportError:
        raise TokenCountError("Run: pip install boto3") from None
    message = {"role": "user", "content": [{"text": text}]}
    return boto3.client("bedrock-runtime").count_tokens(
        modelId=model,
        input={"converse": {"messages": [message]}})["inputTokens"]


_COUNTERS = {
    "openai": _count_openai,
    "anthropic": _count_claude,
    "google": _count_gemini,
    "xai": _count_xai,
    "cohere": _count_cohere,
    "moonshot": _count_moonshot,
    "bedrock": _count_bedrock,
}

_PREFIXES = {
    "gpt": "openai", "o1": "openai", "o3": "openai", "o4": "openai",
    "claude": "anthropic", "gemini": "google", "grok": "xai",
    "command": "cohere", "kimi": "moonshot", "moonshot": "moonshot",
}


def providers() -> list[str]:
    return list(_COUNTERS)


def provider_for_model(model: str) -> str | None:
    return next((p for prefix, p in _PREFIXES.items()
                 if model.startswith(prefix)), None)


async def count_tokens(model: str, text: str,
                       provider: str | None = None,
                       api_key: str | None = None,
                       transport: httpx.AsyncBaseTransport | None = None,
                       ) -> int:
    """Exact count via the provider's official endpoint."""
    provider = provider or provider_for_model(model)
    if provider not in _COUNTERS:
        raise TokenCountError(
            f"Unknown provider for {model!r}. Pass provider= one of "
            f"{providers()}")
    return await _COUNTERS[provider](model, text, api_key, transport)


async def list_models(provider: str, api_key: str | None = None,
                      transport: httpx.AsyncBaseTransport | None = None,
                      ) -> list[str]:
    """Live model list, so new models work without updates."""
    simple = {
        "openai": ("https://api.openai.com/v1/models", "OPENAI_API_KEY"),
        "xai": ("https://api.x.ai/v1/models", "XAI_API_KEY"),
        "moonshot": ("https://api.moonshot.ai/v1/models",
                     "MOONSHOT_API_KEY"),
    }
    if provider in simple:
        url, env = simple[provider]
        data = await _call("GET", url, _bearer(env, api_key),
                           transport=transport)
        return [m["id"] for m in data["data"]]
    if provider == "anthropic":
        data = await _call(
            "GET", "https://api.anthropic.com/v1/models?limit=1000",
            _anthropic(api_key), transport=transport)
        return [m["id"] for m in data["data"]]
    if provider == "google":
        data = await _call("GET", f"{GEMINI}/models?pageSize=1000",
                           _google(api_key), transport=transport)
        return [m["name"].removeprefix("models/")
                for m in data["models"]]
    if provider == "cohere":
        data = await _call(
            "GET", "https://api.cohere.com/v1/models?page_size=1000",
            _bearer("COHERE_API_KEY", api_key), transport=transport)
        return [m["name"] for m in data["models"]]
    if provider == "bedrock":
        try:
            import boto3
        except ImportError:
            raise TokenCountError("Run: pip install boto3") from None
        return [m["modelId"] for m in
                boto3.client("bedrock")
                .list_foundation_models()["modelSummaries"]]
    raise TokenCountError(f"Unknown provider {provider!r}")
