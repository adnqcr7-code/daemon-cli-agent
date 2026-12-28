"""Append-only per-request cost ledger (phase 1, model-cost-ledger idea).

One JSON line per provider request under ``<workspace>/.daemon/
cost-ledger.jsonl``, plus one ``run_outcome`` line when a run ends.
Aggregates are always recomputed from the entries — never stored as
hand-edited totals — so a summary can be audited back to raw records.

Honesty rules: costs are *estimates* from the local price catalog and
are labelled as such (``cost_is_estimate``); cache token counts are
recorded only when the provider's usage payload exposed them, else
``null`` (unknown, never invented as 0).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import project_dir
from .log import get_logger
from .providers.types import Usage

_logger = get_logger("cost_ledger")

LEDGER_FILENAME = "cost-ledger.jsonl"

# Provider usage-extra keys that mean prompt-cache reads / writes.
# Anthropic: cache_read_input_tokens / cache_creation_input_tokens.
# OpenAI-compatible: cached_tokens (sometimes nested, then absent here),
# prompt_cache_hit_tokens (DeepSeek), cached_content_token_count (Gemini
# style). Only flat integer extras reach Usage.extra today.
_CACHE_READ_KEYS = (
    "cache_read_input_tokens", "cached_tokens",
    "prompt_cache_hit_tokens", "cached_content_token_count",
)
_CACHE_CREATION_KEYS = (
    "cache_creation_input_tokens", "prompt_cache_miss_tokens",
)


def _first_extra(usage: Usage, keys: tuple[str, ...]) -> int | None:
    for key in keys:
        value = usage.extra.get(key)
        if isinstance(value, int):
            return value
    return None


@dataclass
class LedgerEntry:
    """One ledger line. ``kind`` is ``request`` or ``run_outcome``."""

    kind: str
    request_id: str
    run_id: str | None
    timestamp: str  # ISO-8601 UTC
    model: str | None = None
    provider: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int | None = None       # None = provider didn't say
    cache_creation_tokens: int | None = None   # None = provider didn't say
    latency_s: float | None = None
    estimated_cost_usd: float | None = None    # None = pricing unknown
    cost_is_estimate: bool = True
    outcome: str = "unknown"  # request: ok/error; run_outcome: completed/…
    route: str | None = None  # cheap / primary / None (routing off)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_json(data: dict[str, Any]) -> LedgerEntry:
        known = {name for name in LedgerEntry.__dataclass_fields__}
        return LedgerEntry(**{k: v for k, v in data.items() if k in known})


def request_entry(*, run_id: str | None, model: str | None,
                  provider: str | None, usage: Usage,
                  estimated_cost_usd: float | None,
                  latency_s: float | None = None, outcome: str = "ok",
                  route: str | None = None,
                  request_id: str | None = None) -> LedgerEntry:
    return LedgerEntry(
        kind="request",
        request_id=request_id or uuid.uuid4().hex[:16],
        run_id=run_id,
        timestamp=datetime.now(UTC).isoformat(),
        model=model, provider=provider,
        input_tokens=int(usage.input_tokens),
        output_tokens=int(usage.output_tokens),
        cache_read_tokens=_first_extra(usage, _CACHE_READ_KEYS),
        cache_creation_tokens=_first_extra(usage, _CACHE_CREATION_KEYS),
        latency_s=round(latency_s, 4) if latency_s is not None else None,
        estimated_cost_usd=estimated_cost_usd,
        outcome=outcome, route=route,
    )


def run_outcome_entry(*, run_id: str | None, outcome: str,
                      model: str | None = None,
                      provider: str | None = None) -> LedgerEntry:
    return LedgerEntry(
        kind="run_outcome",
        request_id=uuid.uuid4().hex[:16],
        run_id=run_id,
        timestamp=datetime.now(UTC).isoformat(),
        model=model, provider=provider,
        outcome=outcome,
    )


@dataclass
class LedgerSummary:
    requests: int = 0
    runs: int = 0
    successful_runs: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens_known: int = 0
    cache_unknown_requests: int = 0
    estimated_cost_usd: float = 0.0       # sum of known estimates only
    cost_unknown_requests: int = 0
    total_latency_s: float = 0.0
    # Estimated cost of requests in completed runs / completed runs.
    # None when no completed run is recorded; partial when some of
    # those requests had unknown pricing (see cost_unknown_requests).
    estimated_cost_per_successful_run_usd: float | None = None
    by_model: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def summarize(entries: list[LedgerEntry]) -> LedgerSummary:
    """Recompute every aggregate from raw entries (reproducible)."""
    summary = LedgerSummary()
    completed_runs: set[str] = set()
    seen_runs: set[str] = set()
    for entry in entries:
        if entry.run_id:
            seen_runs.add(entry.run_id)
        if entry.kind == "run_outcome":
            if entry.outcome == "completed" and entry.run_id:
                completed_runs.add(entry.run_id)
            continue
        if entry.kind != "request":
            continue
        summary.requests += 1
        summary.input_tokens += entry.input_tokens
        summary.output_tokens += entry.output_tokens
        if entry.cache_read_tokens is None:
            summary.cache_unknown_requests += 1
        else:
            summary.cache_read_tokens_known += entry.cache_read_tokens
        if entry.estimated_cost_usd is None:
            summary.cost_unknown_requests += 1
        else:
            summary.estimated_cost_usd += entry.estimated_cost_usd
        if entry.latency_s is not None:
            summary.total_latency_s += entry.latency_s
        bucket = summary.by_model.setdefault(
            entry.model or "unknown",
            {"requests": 0, "input_tokens": 0, "output_tokens": 0,
             "estimated_cost_usd": 0.0, "cost_unknown_requests": 0})
        bucket["requests"] += 1
        bucket["input_tokens"] += entry.input_tokens
        bucket["output_tokens"] += entry.output_tokens
        if entry.estimated_cost_usd is None:
            bucket["cost_unknown_requests"] += 1
        else:
            bucket["estimated_cost_usd"] += entry.estimated_cost_usd
    summary.runs = len(seen_runs)
    summary.successful_runs = len(completed_runs)
    summary.estimated_cost_usd = round(summary.estimated_cost_usd, 6)
    summary.total_latency_s = round(summary.total_latency_s, 4)
    for bucket in summary.by_model.values():
        bucket["estimated_cost_usd"] = round(bucket["estimated_cost_usd"], 6)
    if completed_runs:
        successful_cost = sum(
            entry.estimated_cost_usd or 0.0 for entry in entries
            if entry.kind == "request" and entry.run_id in completed_runs)
        summary.estimated_cost_per_successful_run_usd = round(
            successful_cost / len(completed_runs), 6)
    return summary


class CostLedger:
    """Append-only JSONL ledger for one workspace."""

    def __init__(self, workspace: Path | str) -> None:
        self.workspace = Path(workspace)
        self.path = project_dir(self.workspace) / LEDGER_FILENAME

    def append(self, entry: LedgerEntry) -> bool:
        """Append one entry; False (logged) instead of raising — a
        ledger failure must never break the run it is measuring."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry.to_json(),
                                        ensure_ascii=False) + "\n")
            return True
        except OSError as exc:
            _logger.debug("cost ledger append failed: %s", exc)
            return False

    def entries(self) -> list[LedgerEntry]:
        if not self.path.exists():
            return []
        entries: list[LedgerEntry] = []
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                entries.append(LedgerEntry.from_json(data))
            except (ValueError, TypeError, KeyError) as exc:
                _logger.debug("skipping corrupt ledger line: %s", exc)
        return entries

    def summary(self) -> LedgerSummary:
        return summarize(self.entries())


def ledger_enabled(config) -> bool:
    if config is None:
        return True
    return bool(config.get("optimization.cost_ledger.enabled", True))
