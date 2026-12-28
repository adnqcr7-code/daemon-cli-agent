"""Custom subagents: user-defined agent roles as markdown files.

Drop a file in ``.daemon/agents/`` (project) or ``~/.daemon/agents/``
(user; ``$DAEMON_HOME/agents`` when set) and it becomes a subagent the
main agent can delegate to, alongside the built-in roles::

    ---
    name: sql-reviewer
    description: Reviews SQL migrations for safety. Use before deploys.
    tools: read_file, search_files, glob
    model: upstage/solar-mini-4-5-free
    read_only: true
    ---

    You are a SQL migration reviewer. Check every migration for
    locking, backfill safety and rollback paths...

Frontmatter keys: ``name`` (defaults to the file stem), ``description``,
``tools`` (comma list; absent = inherit the default toolset), ``model``
(absent = session model), ``read_only`` (true/false). The body is the
subagent's system prompt.

Project agents override user agents of the same name. Malformed files
(unreadable, empty body, broken frontmatter) are skipped and reported
in the warnings list — never fatal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .config import daemon_home
from .log import get_logger

_logger = get_logger("custom_agents")

_TRUE = {"true", "yes", "1", "on"}


@dataclass
class CustomAgent:
    name: str
    description: str = ""
    prompt: str = ""
    tools: list[str] | None = None      # None = default toolset
    model: str | None = None            # None = session model
    read_only: bool = False
    source: str = "user"                # "user" | "project"
    path: Path | None = None


class CustomAgentsResult(dict):
    """dict[name, CustomAgent] plus a ``warnings`` list for skipped files."""

    def __init__(self) -> None:
        super().__init__()
        self.warnings: list[str] = []

    @property
    def agents(self) -> dict[str, CustomAgent]:
        return self


def load_custom_agents(workspace: Path | str | None = None,
                       home: Path | str | None = None) -> CustomAgentsResult:
    """Load custom subagents; project definitions override user ones."""
    result = CustomAgentsResult()
    user_dir = (Path(home) if home is not None else daemon_home()) / "agents"
    directories: list[tuple[Path, str]] = [(user_dir, "user")]
    if workspace is not None:
        directories.append((Path(workspace) / ".daemon" / "agents",
                            "project"))
    for directory, source in directories:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            agent, warning = _parse_agent(path, source)
            if warning:
                result.warnings.append(warning)
                _logger.warning("%s", warning)
            if agent is not None:
                result[agent.name] = agent
    return result


def _parse_agent(path: Path, source: str) -> tuple[CustomAgent | None,
                                                   str | None]:
    try:
        text = path.read_text("utf-8")
    except OSError as exc:
        return None, f"custom agent {path}: unreadable ({exc})"
    lines = text.splitlines()
    header: dict[str, str] = {}
    index = 0
    if lines and lines[0].strip() == "---":
        index = 1
        closed = False
        while index < len(lines):
            if lines[index].strip() == "---":
                closed = True
                index += 1
                break
            match = re.match(r"^([\w-]+):\s*(.*)$", lines[index])
            if match:
                header[match.group(1).lower().replace("-", "_")] = \
                    match.group(2).strip().strip("\"'")
            elif lines[index].strip():
                return None, (f"custom agent {path}: malformed "
                              f"frontmatter line {lines[index]!r}")
            index += 1
        if not closed:
            return None, f"custom agent {path}: frontmatter never closed"
    body = "\n".join(lines[index:]).strip()
    if not body:
        return None, f"custom agent {path}: empty system prompt body"
    tools_raw = header.get("tools", "")
    tools = [tool.strip() for tool in tools_raw.split(",")
             if tool.strip()] or None
    return CustomAgent(
        name=header.get("name") or path.stem,
        description=header.get("description", ""),
        prompt=body,
        tools=tools,
        model=header.get("model") or None,
        read_only=header.get("read_only", "").lower() in _TRUE,
        source=source,
        path=path,
    ), None
