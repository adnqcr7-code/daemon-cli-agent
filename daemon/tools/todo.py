"""TodoWrite: the model's visible task checklist.

Claude-Code-style planning surface: for multi-step work the model
publishes its plan as a checklist and keeps it updated as it goes —
exactly one item in progress at a time. State is held per workspace
so the REPL can render it live (``get_todos``) without the tool
knowing anything about the UI.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from ..errors import ToolError
from .base import Tool, ToolContext, ToolOutput

_STATUSES = ("pending", "in_progress", "completed")
_GLYPHS = {"pending": "☐", "in_progress": "◐", "completed": "☑"}

_lock = threading.Lock()
_store: dict[str, list[dict[str, str]]] = {}


def _key(workspace: str | Path) -> str:
    return str(Path(workspace).resolve())


def get_todos(workspace: str | Path) -> list[dict[str, str]]:
    """Current checklist for a workspace ([] when none). REPL-facing."""
    with _lock:
        return [dict(todo) for todo in _store.get(_key(workspace), [])]


def clear_todos(workspace: str | Path) -> None:
    with _lock:
        _store.pop(_key(workspace), None)


def render_todos(todos: list[dict[str, str]]) -> str:
    if not todos:
        return "(no todos)"
    lines = []
    for todo in todos:
        label = todo["content"]
        if todo["status"] == "in_progress" and todo.get("active_form"):
            label = todo["active_form"]
        lines.append(f"{_GLYPHS[todo['status']]} {label}")
    done = sum(1 for t in todos if t["status"] == "completed")
    lines.append(f"({done}/{len(todos)} completed)")
    return "\n".join(lines)


class TodoWriteTool(Tool):
    name = "todo_write"
    description = (
        "Publish or update your task checklist. Use this for any task "
        "with 3+ steps: list the steps up front, keep exactly one "
        "in_progress at a time, and mark items completed as soon as "
        "they are done (do not batch completions). Send the FULL list "
        "every call — it replaces the previous checklist. Skip it for "
        "trivial single-step requests.")
    parameters = {
        "type": "object",
        "properties": {
            "todos": {
                "type": "array",
                "description": "The full checklist, in order",
                "items": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string",
                                    "description": "Imperative step, e.g. 'Fix the login bug'"},
                        "status": {"type": "string",
                                   "enum": list(_STATUSES)},
                        "active_form": {"type": "string",
                                        "description": "Present-continuous form shown while in progress, e.g. 'Fixing the login bug'"},
                    },
                    "required": ["content", "status"],
                },
            },
        },
        "required": ["todos"],
    }
    read_only = False
    mutating = False  # tracking only; touches no files
    category = "planning"
    timeout_s = 10

    async def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        raw = args.get("todos")
        if not isinstance(raw, list):
            raise ToolError("todo_write: 'todos' must be a list")
        todos: list[dict[str, str]] = []
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict):
                raise ToolError(f"todo_write: todos[{index}] must be an object")
            content = str(entry.get("content") or "").strip()
            status = str(entry.get("status") or "").strip()
            if not content:
                raise ToolError(f"todo_write: todos[{index}] has empty content")
            if status not in _STATUSES:
                raise ToolError(
                    f"todo_write: todos[{index}] status must be one of "
                    f"{', '.join(_STATUSES)}, got {status!r}")
            todo = {"content": content, "status": status}
            active_form = str(entry.get("active_form") or "").strip()
            if active_form:
                todo["active_form"] = active_form
            todos.append(todo)
        in_progress = [t for t in todos if t["status"] == "in_progress"]
        if len(in_progress) > 1:
            raise ToolError(
                "todo_write: at most one todo may be in_progress "
                f"(got {len(in_progress)}: "
                + ", ".join(t["content"] for t in in_progress) + ")")
        with _lock:
            _store[_key(ctx.workspace_root)] = todos
        rendered = render_todos(todos)
        return ToolOutput(
            content="Todos updated:\n" + rendered,
            display=rendered,
            metadata={"todos": todos,
                      "completed": sum(1 for t in todos
                                       if t["status"] == "completed"),
                      "total": len(todos)})


def register_todo_tools(registry) -> None:
    registry.register(TodoWriteTool())
