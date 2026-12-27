"""Cheap-first model routing (phase 1, kairos routing idea).

Deterministic policy, opt-in via ``optimization.routing.enabled`` plus
a configured ``models.cheap`` model id on the same provider/adapter.
Simple work (search, summarize, classify, short questions) goes to the
cheap model; complex work (edits, debugging, long/multi-part tasks)
and any run that starts failing escalates to the primary model.

Safe defaults: routing off, or no cheap model configured, or cheap ==
primary all mean *behaviour unchanged* — every request uses the
primary model exactly as before. No live savings are claimed here;
the cost ledger is what measures them after the fact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Verbs that imply mutating or hard reasoning work -> primary model.
_COMPLEX_HINTS = (
    "fix", "debug", "implement", "refactor", "build", "create", "edit",
    "write", "rewrite", "migrate", "optimize", "optimise", "design",
    "architect", "deploy", "merge", "review", "test", "benchmark",
    "investigate", "root cause", "stack trace", "error", "failing",
    "broken", "add a", "add an", "change", "update", "remove", "delete",
)
# Verbs that imply read-only / lightweight work -> cheap model is fine.
_COMPLEX_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(h) for h in _COMPLEX_HINTS) + r")\b")
_SIMPLE_HINTS = (
    "search", "find", "list", "summarize", "summarise", "classify",
    "explain", "what is", "what does", "where is", "where are",
    "show", "describe", "translate", "rename check", "count",
    "which file", "look up", "lookup", "grep",
)


@dataclass(frozen=True)
class RouteDecision:
    model_id: str
    tier: str          # "cheap" or "primary"
    reason: str
    escalated: bool = False


@dataclass(frozen=True)
class RoutingPolicy:
    enabled: bool = False
    cheap_model: str | None = None
    escalate_after_failures: int = 2
    simple_max_chars: int = 600

    @classmethod
    def from_config(cls, config) -> RoutingPolicy:
        if config is None:
            return cls()
        try:
            failures = int(config.get(
                "optimization.routing.escalate_after_failures", 2) or 2)
        except (TypeError, ValueError):
            failures = 2
        try:
            max_chars = int(config.get(
                "optimization.routing.simple_max_chars", 600) or 600)
        except (TypeError, ValueError):
            max_chars = 600
        cheap = config.get("models.cheap")
        return cls(
            enabled=bool(config.get("optimization.routing.enabled", False)),
            cheap_model=str(cheap) if cheap else None,
            escalate_after_failures=max(1, failures),
            simple_max_chars=max(1, max_chars),
        )

    def active(self, primary_model: str) -> bool:
        return bool(self.enabled and self.cheap_model
                    and self.cheap_model != primary_model)

    def classify(self, task_text: str) -> str:
        """``simple`` or ``complex`` — deterministic, no model call."""
        text = (task_text or "").strip().lower()
        if not text:
            return "complex"
        if len(text) > self.simple_max_chars:
            return "complex"
        if "```" in text:  # pasted code: treat as real work
            return "complex"
        if _COMPLEX_RE.search(text):
            return "complex"
        if any(hint in text for hint in _SIMPLE_HINTS):
            return "simple"
        # Short question with no edit verbs: cheap model can answer it.
        if len(text) <= 200 and text.endswith("?"):
            return "simple"
        return "complex"

    def decide(self, task_text: str, *, primary_model: str,
               failures: int = 0) -> RouteDecision:
        if not self.active(primary_model):
            return RouteDecision(primary_model, "primary",
                                 "routing off or no cheap model configured")
        if failures >= self.escalate_after_failures:
            return RouteDecision(
                primary_model, "primary",
                f"escalated after {failures} failed tool call(s)",
                escalated=True)
        if self.classify(task_text) == "simple":
            return RouteDecision(self.cheap_model or primary_model,
                                 "cheap", "simple task, cheap-first")
        return RouteDecision(primary_model, "primary", "complex task")
