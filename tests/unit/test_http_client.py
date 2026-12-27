import os

from daemon.http_client import _sanitize_no_proxy, async_client


def test_sanitize_unbrackets_ipv6():
    assert _sanitize_no_proxy("localhost,[::1],127.0.0.1") == \
        "localhost,::1,127.0.0.1"
    assert _sanitize_no_proxy("[fd8b::1]:3128") == "fd8b::1:3128"
    assert _sanitize_no_proxy("example.com,.example.org") == \
        "example.com,.example.org"


def test_async_client_survives_bracketed_ipv6_no_proxy(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,[::1],[fd8b::99::1]")
    monkeypatch.setenv("no_proxy", "localhost,[::1]")
    client = async_client(timeout=5.0)
    try:
        # environment is restored untouched after construction
        assert os.environ["NO_PROXY"] == "localhost,[::1],[fd8b::99::1]"
    finally:
        import asyncio
        asyncio.run(client.aclose())


def test_logo_lines_spell_daemon():
    from daemon.ui.render import _logo_lines

    lines = _logo_lines(scale=1)
    assert len(lines) == 5
    assert all("█" in line for line in lines)
    assert max(len(line) for line in lines) == 35
    assert max(len(line) for line in _logo_lines(scale=2)) == 70


def test_kilo_422_key_limit_is_quota_not_raw_json() -> None:
    """Kilo surfaces an exhausted upstream free key as HTTP 422
    "Key limit exceeded (daily limit)" — that is a quota error with a
    clean rotate message, not a raw JSON dump."""
    import httpx

    from daemon.providers.base import ProviderAdapter

    response = httpx.Response(
        422, text='{"error":"Key limit exceeded (daily limit)"}')
    assert ProviderAdapter._is_quota_error(response)
    assert not ProviderAdapter._is_quota_error(
        httpx.Response(422, text='{"error":"bad request"}'))
