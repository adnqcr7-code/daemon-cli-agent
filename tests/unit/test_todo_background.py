"""TodoWrite + background shell tools."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from conftest import run
from daemon.errors import ToolError
from daemon.sandbox import ShellPolicy
from daemon.tools import default_registry
from daemon.tools.background import (
    BashBackgroundTool,
    BashKillTool,
    BashOutputTool,
    list_background_tasks,
)
from daemon.tools.base import ToolContext
from daemon.tools.todo import TodoWriteTool, clear_todos, get_todos


@pytest.fixture()
def ctx(tmp_path):
    clear_todos(tmp_path)
    return ToolContext(tmp_path)


def _wait_output(ctx, task_id, needle, timeout=10.0):
    deadline = time.time() + timeout
    seen = ""
    while time.time() < deadline:
        out = run(BashOutputTool().run({"task_id": task_id}, ctx))
        seen += out.content
        if needle in seen:
            return out, seen
        time.sleep(0.05)
    raise AssertionError(f"{needle!r} never appeared; saw: {seen!r}")


# ------------------------------------------------------------------- todo

def test_todo_write_stores_and_renders(ctx):
    out = run(TodoWriteTool().run({"todos": [
        {"content": "Read the code", "status": "completed"},
        {"content": "Fix the bug", "status": "in_progress",
         "active_form": "Fixing the bug"},
        {"content": "Run tests", "status": "pending"},
    ]}, ctx))
    assert not out.is_error
    assert "☑ Read the code" in out.content
    assert "◐ Fixing the bug" in out.content  # active_form while running
    assert "☐ Run tests" in out.content
    assert "(1/3 completed)" in out.content
    stored = get_todos(ctx.workspace_root)
    assert [t["status"] for t in stored] == [
        "completed", "in_progress", "pending"]


def test_todo_write_replaces_previous_list(ctx):
    tool = TodoWriteTool()
    run(tool.run({"todos": [{"content": "Old", "status": "pending"}]}, ctx))
    run(tool.run({"todos": [{"content": "New", "status": "in_progress"}]}, ctx))
    assert [t["content"] for t in get_todos(ctx.workspace_root)] == ["New"]


def test_todo_rejects_two_in_progress(ctx):
    with pytest.raises(ToolError, match="at most one"):
        run(TodoWriteTool().run({"todos": [
            {"content": "A", "status": "in_progress"},
            {"content": "B", "status": "in_progress"},
        ]}, ctx))
    assert get_todos(ctx.workspace_root) == []  # nothing stored on failure


def test_todo_rejects_bad_status_and_empty_content(ctx):
    with pytest.raises(ToolError, match="status must be one of"):
        run(TodoWriteTool().run(
            {"todos": [{"content": "A", "status": "doing"}]}, ctx))
    with pytest.raises(ToolError, match="empty content"):
        run(TodoWriteTool().run(
            {"todos": [{"content": "  ", "status": "pending"}]}, ctx))


def test_todo_clear_and_workspace_isolation(ctx, tmp_path):
    other = tmp_path / "elsewhere"
    other.mkdir()
    run(TodoWriteTool().run(
        {"todos": [{"content": "Mine", "status": "pending"}]}, ctx))
    assert get_todos(other) == []
    clear_todos(ctx.workspace_root)
    assert get_todos(ctx.workspace_root) == []


# ------------------------------------------------------------- background

def test_background_echo_and_poll(ctx):
    out = run(BashBackgroundTool().run(
        {"command": "echo hello-bg", "description": "greet"}, ctx))
    task_id = out.metadata["task_id"]
    assert task_id.startswith("bg_")
    final, seen = _wait_output(ctx, task_id, "hello-bg")
    assert "completed" in final.content or "hello-bg" in seen
    # second poll: no duplicate output
    again = run(BashOutputTool().run({"task_id": task_id}, ctx))
    assert "hello-bg" not in again.content
    assert "no new output" in again.content


def test_background_incremental_output(ctx):
    out = run(BashBackgroundTool().run(
        {"command": "echo first; sleep 0.4; echo second"}, ctx))
    task_id = out.metadata["task_id"]
    _wait_output(ctx, task_id, "first")
    _, seen = _wait_output(ctx, task_id, "second")
    assert "first" not in seen.split("second")[0].replace("first", "", 0) \
        or seen.count("first") <= 1


def test_background_kill_long_sleep(ctx):
    out = run(BashBackgroundTool().run({"command": "sleep 60"}, ctx))
    task_id = out.metadata["task_id"]
    tasks = list_background_tasks(ctx.workspace_root)
    assert any(t["task_id"] == task_id and t["status"] == "running"
               for t in tasks)
    killed = run(BashKillTool().run({"task_id": task_id}, ctx))
    assert "killed" in killed.content
    status = run(BashOutputTool().run({"task_id": task_id}, ctx))
    assert "completed" in status.content
    # killing again is a clean no-op, not an error
    again = run(BashKillTool().run({"task_id": task_id}, ctx))
    assert "already completed" in again.content


def test_background_unknown_task_errors(ctx):
    with pytest.raises(ToolError, match="No background task"):
        run(BashOutputTool().run({"task_id": "bg_9999"}, ctx))
    with pytest.raises(ToolError, match="No background task"):
        run(BashKillTool().run({"task_id": "bg_9999"}, ctx))


def test_background_respects_shell_policy(ctx):
    policy = ShellPolicy(
        backend_name=None, backend_available=False,
        sandbox_requested=False, sandbox_level="off",
        shell_enabled=False, allow_unsandboxed=False,
        no_shell=True, reason="shell tool disabled via --no-shell")
    ctx.config = SimpleNamespace(shell_policy=policy)
    with pytest.raises(ToolError, match="--no-shell"):
        run(BashBackgroundTool().run({"command": "echo nope"}, ctx))
    assert list_background_tasks(ctx.workspace_root) == []


def test_background_runs_in_workspace(ctx):
    out = run(BashBackgroundTool().run(
        {"command": "pwd; echo marker > bg-marker.txt"}, ctx))
    task_id = out.metadata["task_id"]
    _wait_output(ctx, task_id, str(ctx.workspace_root))
    deadline = time.time() + 5
    while time.time() < deadline and not (
            ctx.workspace_root / "bg-marker.txt").exists():
        time.sleep(0.05)
    assert (ctx.workspace_root / "bg-marker.txt").read_text().strip() == "marker"


def test_tools_registered_in_default_registry():
    names = default_registry().names()
    for expected in ("todo_write", "bash_background", "bash_output",
                     "bash_kill"):
        assert expected in names
