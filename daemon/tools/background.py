"""Background shell tasks: long-running commands the agent can poll.

Claude-Code-style ``run_in_background`` split into three tools:
``bash_background`` starts a command and returns a task id,
``bash_output`` returns status plus only the output produced since
the last read, ``bash_kill`` terminates it.

Same safety contract as ``run_command``: the shell policy from
``daemon.sandbox`` decides whether shell execution is allowed at
all, the sandbox plan wraps the command when configured, and
credential environment variables are stripped. Output is buffered
in memory, capped, and tasks are keyed by workspace so the REPL
can list them (``list_background_tasks``).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import ToolError
from ..security import strip_secret_env
from .base import Tool, ToolContext, ToolOutput
from .shell import shell_argv

_MAX_BUFFER_CHARS = 200_000


@dataclass
class _BackgroundTask:
    task_id: str
    command: str
    description: str
    workspace: str
    process: subprocess.Popen
    started_at: float = field(default_factory=time.time)
    buffer: str = ""
    read_offset: int = 0
    truncated: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def status(self) -> str:
        return "running" if self.process.poll() is None else "completed"

    @property
    def exit_code(self) -> int | None:
        return self.process.poll()


_lock = threading.Lock()
_tasks: dict[str, dict[str, _BackgroundTask]] = {}
_counter = 0


def _key(workspace: str | Path) -> str:
    return str(Path(workspace).resolve())


def list_background_tasks(workspace: str | Path) -> list[dict[str, Any]]:
    """Snapshot of background tasks for a workspace. REPL-facing."""
    with _lock:
        tasks = list(_tasks.get(_key(workspace), {}).values())
    return [{
        "task_id": task.task_id,
        "command": task.command,
        "description": task.description,
        "status": task.status,
        "exit_code": task.exit_code,
        "started_at": task.started_at,
    } for task in tasks]


def _get_task(workspace: Path, task_id: str) -> _BackgroundTask:
    with _lock:
        task = _tasks.get(_key(workspace), {}).get(task_id)
    if task is None:
        raise ToolError(
            f"No background task '{task_id}' in this workspace. "
            "Start one with bash_background.")
    return task


def _pump(task: _BackgroundTask) -> None:
    assert task.process.stdout is not None
    for raw in task.process.stdout:
        text = raw.decode("utf-8", errors="replace")
        with task.lock:
            if len(task.buffer) < _MAX_BUFFER_CHARS:
                task.buffer += text[:_MAX_BUFFER_CHARS - len(task.buffer)]
                if len(task.buffer) >= _MAX_BUFFER_CHARS:
                    task.truncated = True
            else:
                task.truncated = True


def _enforce_shell_policy(ctx: ToolContext) -> None:
    """Identical gate to run_command (daemon/tools/shell.py)."""
    from ..sandbox import emit_shell_policy_warning, resolve_shell_policy

    policy = getattr(ctx.config, "shell_policy", None)
    if policy is None:
        policy = resolve_shell_policy(ctx.config)
    emit_shell_policy_warning(policy)
    if not policy.shell_enabled:
        raise ToolError(policy.refusal)


class BashBackgroundTool(Tool):
    name = "bash_background"
    description = (
        "Start a shell command in the background (dev server, watcher, "
        "long build) and return immediately with a task id. Poll it "
        "with bash_output, stop it with bash_kill. For quick commands "
        "use run_command instead.")
    parameters = {
        "type": "object",
        "properties": {
            "command": {"type": "string",
                        "description": "The command line to run"},
            "description": {"type": "string",
                            "description": "Short label for the task"},
        },
        "required": ["command"],
    }
    mutating = True
    category = "shell"
    timeout_s = 30

    async def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        command = str(args.get("command") or "").strip()
        if not command:
            raise ToolError("Empty command.")
        _enforce_shell_policy(ctx)

        from ..sandbox import plan_for

        argv = shell_argv() + [command]
        plan = plan_for(ctx.config, ctx.workspace_root)
        if plan is not None:
            argv = plan.wrap(argv, ctx.workspace_root)
        try:
            process = subprocess.Popen(
                argv,
                cwd=str(ctx.workspace_root),
                env=strip_secret_env(None),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=(not sys.platform.startswith("win")),
            )
        except OSError as exc:
            raise ToolError(f"Cannot start background command: {exc}") from exc

        global _counter
        with _lock:
            _counter += 1
            task_id = f"bg_{_counter}"
            task = _BackgroundTask(
                task_id=task_id,
                command=command,
                description=str(args.get("description") or command)[:120],
                workspace=_key(ctx.workspace_root),
                process=process)
            _tasks.setdefault(task.workspace, {})[task_id] = task
        threading.Thread(target=_pump, args=(task,),
                         name=f"daemon-{task_id}", daemon=True).start()
        return ToolOutput(
            content=(f"Started background task {task_id}: {command}\n"
                     f"Poll with bash_output(task_id='{task_id}'), "
                     f"stop with bash_kill(task_id='{task_id}')."),
            metadata={"task_id": task_id, "status": "running"})


class BashOutputTool(Tool):
    name = "bash_output"
    description = (
        "Check a background task: returns its status and only the "
        "output produced since your last bash_output call for it.")
    parameters = {
        "type": "object",
        "properties": {
            "task_id": {"type": "string",
                        "description": "Id returned by bash_background, e.g. bg_1"},
        },
        "required": ["task_id"],
    }
    read_only = True
    category = "shell"
    timeout_s = 10

    async def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        task = _get_task(ctx.workspace_root, str(args.get("task_id") or ""))
        with task.lock:
            new_output = task.buffer[task.read_offset:]
            task.read_offset = len(task.buffer)
            truncated = task.truncated
        status = task.status
        header = f"[{task.task_id}] {status}"
        if task.exit_code is not None:
            header += f" (exit code {task.exit_code})"
        body = new_output if new_output else "(no new output)"
        if truncated:
            body += "\n[output buffer capped at 200KB; oldest output dropped]"
        return ToolOutput(
            content=f"{header}\n{body}",
            is_error=(status == "completed" and task.exit_code not in (0, None)),
            metadata={"task_id": task.task_id, "status": status,
                      "exit_code": task.exit_code})


class BashKillTool(Tool):
    name = "bash_kill"
    description = "Terminate a background task started with bash_background."
    parameters = {
        "type": "object",
        "properties": {
            "task_id": {"type": "string",
                        "description": "Id returned by bash_background, e.g. bg_1"},
        },
        "required": ["task_id"],
    }
    mutating = True
    category = "shell"
    timeout_s = 15

    async def run(self, args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
        task = _get_task(ctx.workspace_root, str(args.get("task_id") or ""))
        if task.process.poll() is not None:
            return ToolOutput(
                content=f"[{task.task_id}] already completed "
                        f"(exit code {task.exit_code}); nothing to kill.",
                metadata={"task_id": task.task_id, "status": "completed",
                          "exit_code": task.exit_code})
        _terminate(task.process)
        return ToolOutput(
            content=f"[{task.task_id}] killed: {task.command}",
            metadata={"task_id": task.task_id, "status": "killed"})


def _terminate(process: subprocess.Popen) -> None:
    try:
        if sys.platform.startswith("win"):
            process.kill()
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            process.kill()
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            if not sys.platform.startswith("win"):
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            else:
                process.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def register_background_tools(registry) -> None:
    registry.register(BashBackgroundTool())
    registry.register(BashOutputTool())
    registry.register(BashKillTool())
