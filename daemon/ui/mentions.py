"""@file mentions in REPL input, Claude-Code style.

``@path/to/file.py`` in a prompt inlines that file's contents (capped)
into the message the model sees; ``@dir/`` inlines a directory listing.
Mentions that don't resolve to a real path inside the workspace are
left as literal text, so email addresses and decorators survive.
"""

from __future__ import annotations

import re
from pathlib import Path

_MENTION = re.compile(r"(?<![\w@])@([\w./~-]+)")
_MAX_FILE_CHARS = 24_000
_MAX_DIR_ENTRIES = 100


def expand_mentions(text: str, workspace: Path) -> tuple[str, list[str]]:
    """Return (expanded_text, resolved_paths)."""
    workspace = Path(workspace).resolve()
    resolved: list[str] = []
    blocks: list[str] = []

    def _replace(match: re.Match) -> str:
        raw = match.group(1).rstrip(".,;:)")
        candidate = (workspace / raw).resolve()
        try:
            candidate.relative_to(workspace)
        except ValueError:
            return match.group(0)
        if candidate.is_file():
            try:
                content = candidate.read_text("utf-8", errors="replace")
            except OSError:
                return match.group(0)
            truncated = len(content) > _MAX_FILE_CHARS
            content = content[:_MAX_FILE_CHARS]
            resolved.append(raw)
            blocks.append(
                f'<file path="{raw}">\n{content}\n'
                + ("[truncated]\n" if truncated else "")
                + "</file>")
            return f"@{raw}"
        if candidate.is_dir():
            entries = sorted(
                entry.name + ("/" if entry.is_dir() else "")
                for entry in candidate.iterdir()
                if not entry.name.startswith(".git"))
            resolved.append(raw)
            blocks.append(
                f'<directory path="{raw}">\n'
                + "\n".join(entries[:_MAX_DIR_ENTRIES])
                + "\n</directory>")
            return f"@{raw}"
        return match.group(0)

    expanded = _MENTION.sub(_replace, text)
    if blocks:
        expanded = expanded + "\n\n" + "\n\n".join(blocks)
    return expanded, resolved


def mention_candidates(workspace: Path, prefix: str,
                       limit: int = 20) -> list[str]:
    """Workspace paths matching a partial @mention, for completion."""
    workspace = Path(workspace)
    results: list[str] = []
    skip = {".git", ".venv", "node_modules", "__pycache__", ".daemon"}
    for path in workspace.rglob("*"):
        if any(part in skip for part in path.parts):
            continue
        relative = str(path.relative_to(workspace))
        if path.is_dir():
            relative += "/"
        if prefix.lower() in relative.lower():
            results.append(relative)
            if len(results) >= limit:
                break
    return sorted(results)
