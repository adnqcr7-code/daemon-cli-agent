"""Rich-based terminal renderer implementing the AgentUI callbacks.

Also provides the building blocks the CLI and REPL use: banners, model
lines, diffs, approval prompts, task lists and usage/cost lines. Every
piece of output passes through the global secret redactor.
"""

from __future__ import annotations

import os
import sys
from typing import IO

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ..agent.runtime import AgentUI
from ..permissions import Decision
from ..providers.types import RemoteModel, Usage
from ..security import redact
from ..tools.base import ToolOutput
from .themes import Theme, supports_unicode

_GLYPHS = {
    "unicode": {"bullet": "•", "arrow": "→", "done": "✔", "fail": "✖",
                "spark": "◆", "tool": "▸", "prompt": "❯", "branch": "└"},
    "ascii": {"bullet": "-", "arrow": "->", "done": "[ok]", "fail": "[!]",
              "spark": "*", "tool": ">", "prompt": ">", "branch": "|-"},
}


# Block-pixel DAEMON wordmark, in the spirit of modern coding-agent CLIs:
# chunky square letters, bright top half, grey bottom half.
_LOGO_GLYPHS = {
    "D": ("████ ", "█   █", "█   █", "█   █", "████ "),
    "A": (" ███ ", "█   █", "█████", "█   █", "█   █"),
    "E": ("█████", "█    ", "████ ", "█    ", "█████"),
    "M": ("█   █", "██ ██", "█ █ █", "█   █", "█   █"),
    "O": (" ███ ", "█   █", "█   █", "█   █", " ███ "),
    "N": ("█   █", "██  █", "█ █ █", "█  ██", "█   █"),
}


def _logo_lines(word: str = "DAEMON", *, scale: int = 2) -> list[str]:
    rows = []
    for row in range(5):
        line = " ".join(_LOGO_GLYPHS[letter][row] for letter in word)
        if scale == 2:
            line = "".join(char * 2 for char in line)
        rows.append(line.rstrip())
    return rows


class Renderer(AgentUI):
    def __init__(self, theme: Theme, *, stream: IO | None = None,
                 plain: bool = False, show_tool_output: bool = True,
                 diff_max_lines: int = 200,
                 diff_max_tokens: int = 8000) -> None:
        self.theme = theme
        self.plain = plain
        self.show_tool_output = show_tool_output
        # Diff display budget (§2.5): the post-edit display is
        # truncated past this, with a marker (same budget as the ASK
        # preview, so the prompt shows what the edit will report).
        self.diff_max_lines = diff_max_lines
        self.diff_max_tokens = diff_max_tokens
        self.console = Console(
            file=stream or sys.stdout,
            no_color=plain or bool(os.environ.get("NO_COLOR")),
            highlight=False,
            soft_wrap=False,
        )
        self.glyphs = _GLYPHS["unicode" if supports_unicode() else "ascii"]
        self._cumulative_cost = 0.0

    # ------------------------------------------------------------- helpers

    def _g(self, key: str) -> str:
        return self.glyphs[key]

    def styled(self, role: str, text: str) -> Text:
        return Text(redact(text), style=self.theme.style(role))

    def line(self, role: str, text: str, *, end: str = "\n") -> None:
        self.console.print(self.styled(role, text), end=end,
                           markup=False, highlight=False)

    def print(self, text: str) -> None:
        self.console.print(redact(text), markup=False, highlight=False)

    def rule(self, title: str = "") -> None:
        if self.plain:
            self.print(f"--- {title} " + "-" * max(0, 40 - len(title)) if title
                       else "-" * 44)
            return
        self.console.rule(self.styled("accent", title) if title else "",
                          style=self.theme.style("border"))

    # --------------------------------------------------------------- banner

    def banner(self, model: RemoteModel | None = None,
               mode: str = "build") -> None:
        if self.plain:
            self.print(f"daemon ({mode} mode)"
                       + (f" - {model.model_id}" if model else ""))
            return
        width = self.console.width or 80
        scale = 2 if width >= 76 else 1
        lines = _logo_lines(scale=scale)
        logo_width = max(len(line) for line in lines)
        pad = " " * max(0, (width - logo_width) // 2)
        # Bright top half, grey bottom half - the two-tone block look.
        row_styles = [self.theme.style("accent"), self.theme.style("accent"),
                      self.theme.style("muted"), "grey42", "grey42"]
        frame_width = logo_width + 8
        frame_pad = " " * max(0, (width - frame_width) // 2)
        border = self.theme.style("border")
        self.console.print()
        self.console.print(
            Text(frame_pad + "┌" + "─" * (frame_width - 2) + "┐",
                 style=border), markup=False, highlight=False)
        self.console.print(
            Text(frame_pad + "│" + " " * (frame_width - 2) + "│",
                 style=border), markup=False, highlight=False)
        for line, style in zip(lines, row_styles):
            inner = "   " + line.ljust(logo_width) + "   "
            row = Text(frame_pad, style=border)
            row.append("│", style=border)
            row.append(inner, style=f"bold {style}")
            row.append("│", style=border)
            self.console.print(row, markup=False, highlight=False)
        self.console.print(
            Text(frame_pad + "│" + " " * (frame_width - 2) + "│",
                 style=border), markup=False, highlight=False)
        self.console.print(
            Text(frame_pad + "└" + "─" * (frame_width - 2) + "┘",
                 style=border), markup=False, highlight=False)
        self.console.print()
        tagline = "the engineering agent"
        self.console.print(
            Text(tagline.center(width), style=self.theme.style("muted")),
            markup=False, highlight=False)
        meta = [mode]
        if model:
            meta.append(model.model_id)
            meta.append(model.provider)
        meta.append(f"daemon v{_version()}")
        self.console.print(
            Text(" · ".join(meta).center(width),
                 style=self.theme.style("dim")),
            markup=False, highlight=False)
        self.console.print()

    # ------------------------------------------------------------ agent UI

    async def text_delta(self, delta: str, *, thinking: bool = False) -> None:
        style = self.theme.style("thinking") if thinking else None
        self.console.print(redact(delta), end="", markup=False,
                           highlight=False, style=style)

    async def text_done(self) -> None:
        self.console.print()

    def user_echo(self, text: str) -> None:
        """The user's message, opencode-style: accent bar, bold text."""
        if self.plain:
            self.print(f"> {text}")
            return
        self.console.print()
        for index, part in enumerate(redact(text).splitlines() or [""]):
            row = Text("┃ ", style=self.theme.style("accent"))
            row.append(part, style="bold" if index == 0 else "")
            self.console.print(row, markup=False, highlight=False)
        self.console.print()

    async def tool_start(self, name: str, summary: str) -> None:
        row = Text("  ⚙ ", style=self.theme.style("dim"))
        row.append(name, style=self.theme.style("tool"))
        if summary:
            row.append(f"  {redact(summary)}",
                       style=self.theme.style("muted"))
        self.console.print(row, markup=False, highlight=False)

    async def tool_end(self, name: str, output: ToolOutput) -> None:
        # Success is silent (the ⚙ line already said what ran, diffs
        # still render below); only failures get their own line.
        if output.is_error:
            self.line("tool_err",
                      f"  {self._g('fail')} {name} failed: "
                      f"{output.content.splitlines()[0] if output.content else ''}")
        # Consume ToolOutput.display (§2.5): the diff the edit
        # reported, truncated to the same budget as the ASK preview.
        if (not output.is_error and output.display
                and self.show_tool_output):
            from ..diffs import truncate_diff

            self.render_diff(truncate_diff(
                output.display, max_lines=self.diff_max_lines,
                max_tokens=self.diff_max_tokens))

    async def tool_line(self, tool: str, line: str) -> None:
        if self.show_tool_output and line.strip():
            self.line("dim", f"  {self._g('branch')} {line}")

    async def usage(self, usage: Usage, cost_usd: float | None,
                    cumulative_cost: float | None) -> None:
        parts = [f"{usage.input_tokens:,} in / {usage.output_tokens:,} out"]
        if cost_usd is not None:
            parts.append(f"${cost_usd:.4f}")
        if cumulative_cost:
            parts.append(f"session ${cumulative_cost:.2f}")
        self.line("usage", f"  {self._g('spark')} " + " · ".join(parts))

    async def notice(self, message: str, level: str = "info") -> None:
        role = {"info": "dim", "warn": "warn", "error": "error",
                "success": "success"}.get(level, "dim")
        self.line(role, f"  {self._g('bullet')} {message}")

    async def approval(self, decision: Decision) -> tuple[bool, bool]:
        return self.approve(decision)

    # ------------------------------------------------------------- approval

    def approve(self, decision: Decision) -> tuple[bool, bool]:
        """Interactive approval prompt. Returns (approved, remember)."""
        if self.plain or not sys.stdin.isatty():
            return False, False
        header = Text("APPROVAL REQUIRED", style=f"bold {self.theme.style('warn')}")
        body_lines = [f"action      {decision.summary}"]
        if decision.files:
            body_lines.append("files       " + ", ".join(decision.files[:8]))
        if decision.details:
            # The plan-execution gate (review round 1, R1-3): the
            # user approves the task list they see, not a goal line.
            body_lines.append("tasks       (approving exactly these tasks)")
            body_lines.extend(f"  {line}" for line in decision.details)
        if decision.reasons:
            body_lines.append("why         " + "; ".join(decision.reasons[:4]))
        body_lines.append(
            "reversible  " + ("yes - checkpointed" if decision.reversible else
                              ("NO" if decision.dangerous else "maybe")))
        if decision.dangerous:
            body_lines.append("DANGER      this action is destructive")
        self.console.print(Panel("\n".join(body_lines), title=header,
                                 border_style=self.theme.style("warn")))
        # The diff preview (§2.5): the actual unified diff the edit
        # would produce, computed without mutating anything. Shown
        # under the panel, before the prompt, so the decision is made
        # on the change itself — not on a description of it.
        if decision.diff_preview:
            self.line("muted", "proposed change:")
            self.render_diff(decision.diff_preview)
        try:
            answer = self.console.input(
                f"[{self.theme.style('prompt')}]allow? "
                f"[y]es / [n]o / [a]lways this session > [/]").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False, False
        if answer in ("y", "yes"):
            return True, False
        if answer in ("a", "always"):
            return True, True
        return False, False

    # ---------------------------------------------------------------- diffs

    def render_diff(self, diff_text: str) -> None:
        for line in redact(diff_text).splitlines():
            if line.startswith("+"):
                self.line("add", line)
            elif line.startswith("-"):
                self.line("del", line)
            elif line.startswith("@@"):
                self.line("hunk", line)
            else:
                self.line("text", line)

    # --------------------------------------------------------------- tables

    def models_table(self, models: list[RemoteModel]) -> None:
        table = Table(title="Models", border_style=self.theme.style("border"),
                      title_style=self.theme.style("header"))
        for column in ("model", "provider", "context", "tools", "reasoning",
                       "$/Mtok in", "$/Mtok out"):
            table.add_column(column)
        for model in models:
            caps = model.capabilities
            table.add_row(
                escape(model.model_id), escape(model.provider),
                _fmt_ctx(caps.context_window),
                _fmt_bool(caps.tool_calling), _fmt_bool(caps.reasoning),
                _fmt_price(caps.input_price_per_mtok),
                _fmt_price(caps.output_price_per_mtok),
            )
        self.console.print(table)

    def tools_table(self, tools) -> None:
        table = Table(title="Tools", border_style=self.theme.style("border"),
                      title_style=self.theme.style("header"))
        table.add_column("name")
        table.add_column("category")
        table.add_column("access")
        table.add_column("description", overflow="fold")
        for tool in tools:
            access = ("read" if tool.read_only else
                      "network" if tool.network else "write/execute")
            table.add_row(escape(tool.name), escape(tool.category), access,
                          escape(tool.description[:100]))
        self.console.print(table)

    def task_list(self, tracker) -> None:
        self.print(tracker.render())

    def session_line(self, session) -> None:
        self.line("muted", f"session {session.meta.id} · "
                           f"{len(session.messages)} messages · "
                           f"{session.usage.input_tokens:,}/"
                           f"{session.usage.output_tokens:,} tokens")

    def token_counter(self, tokens: int, budget: int | None, window: int | None) -> None:
        """Display token counter with context window usage."""
        if budget and budget > 0:
            pct = tokens / budget * 100
            bar_len = 20
            filled = int(bar_len * pct / 100)
            bar = "█" * filled + "░" * (bar_len - filled)
            self.line("usage", f"context: {tokens:,}/{budget:,} ({pct:.0f}%) [{bar}]")
        elif window:
            self.line("usage", f"context: {tokens:,} tokens (window: {window:,})")
        else:
            self.line("usage", f"context: {tokens:,} tokens")


def _fmt_ctx(value: int | None) -> str:
    if value is None:
        return "?"
    if value >= 1000:
        return f"{value // 1000}k"
    return str(value)


def _fmt_bool(value: bool | None) -> str:
    return {True: "yes", False: "no", None: "?"}[value]


def _fmt_price(value: float | None) -> str:
    return "~" + f"{value:g}" if value is not None else "?"


def _version() -> str:
    from .. import __version__

    return __version__
