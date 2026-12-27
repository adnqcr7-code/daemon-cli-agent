"""Shared httpx client construction.

httpx (<=0.29) crashes at client construction when ``NO_PROXY`` /
``no_proxy`` contains a bracketed IPv6 entry such as ``[::1]`` — a
form several proxy setups export — raising ``InvalidURL: Invalid
port: ':1]'`` before any request is made. That took down every HTTP
path (providers, MCP-over-HTTP, web tools) in such environments.

``async_client`` is a drop-in replacement for ``httpx.AsyncClient``
that unbrackets IPv6 no-proxy entries (``[::1]`` -> ``::1``, which
httpx parses fine) only for the duration of construction, leaving
the process environment untouched afterwards.
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx

_BRACKETED_IPV6 = re.compile(r"\[([0-9A-Fa-f:]*:[0-9A-Fa-f:.]*)\](:\d+)?")


def _sanitize_no_proxy(value: str) -> str:
    entries = []
    for entry in value.split(","):
        entry = entry.strip()
        match = _BRACKETED_IPV6.fullmatch(entry)
        if match:
            entry = match.group(1) + (match.group(2) or "")
        if entry:
            entries.append(entry)
    return ",".join(entries)


from contextlib import contextmanager


@contextmanager
def _clean_no_proxy():
    saved: dict[str, str | None] = {}
    for key in ("NO_PROXY", "no_proxy"):
        original = os.environ.get(key)
        if original and "[" in original:
            saved[key] = original
            os.environ[key] = _sanitize_no_proxy(original)
    try:
        yield
    finally:
        for key, original in saved.items():
            if original is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = original


def async_client(**kwargs: Any) -> httpx.AsyncClient:
    """Build an ``httpx.AsyncClient`` immune to bracketed-IPv6 NO_PROXY."""
    with _clean_no_proxy():
        return httpx.AsyncClient(**kwargs)


def sync_client(**kwargs) -> httpx.Client:
    """httpx.Client that survives bracketed-IPv6 NO_PROXY entries."""
    with _clean_no_proxy():
        return httpx.Client(**kwargs)
