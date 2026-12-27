"""User hooks: shell commands fired on agent lifecycle events.

Claude-Code-style hooks, configured in TOML (user ``~/.daemon/config.toml``
or project ``<workspace>/.daemon/config.toml``)::

    [hooks]
    PreToolUse = [
      {matcher = "write_file|edit_file", command = "./scripts/guard.sh"},
    ]
    PostToolUse = [
      {matcher = "edit_file", command = "ruff check --fix $DAEMON_FILE"},
    ]
    UserPromptSubmit = [{command = "echo 'remember: run tests'"}]
    Stop = [{command = "notify-send 'daemon done'"}]
    SessionStart = [{command = "git status --short"}]

Contract per hook invocation:

* The hook runs through the shell in the workspace, with a JSON payload
  on stdin: ``{"event": ..., "tool_name": ..., "tool_input": {...},
  "prompt": ..., "cwd": ...}`` (fields vary by event) and
  ``DAEMON_HOOK_EVENT`` / ``DAEMON_WORKSPACE`` in the environment.
* ``matcher`` is a regex matched against the tool name for tool events;
  empty/absent matches everything. Invalid regex = hook skipped.
* Exit code 2 blocks the action; stderr is the block message shown to
  the model/user.
* Exit code 0 with JSON stdout ``{"decision": "block", "reason": "..."}``
  also blocks; ``{"additionalContext": "..."}`` (or plain-text stdout)
  is appended as extra context for the model.
* Any other exit code, a timeout, or a spawn failure is logged and
  ignored — hooks must never crash or wedge the agent.
* Default timeout 30s per hook, override with ``timeout = <seconds>``.

Missing or malformed configuration simply means no hooks.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .log import audit, get_logger

_logger = get_logger("hooks")

EVENTS = ("PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop",
          "SessionStart")
_DEFAULT_TIMEOUT = 30.0


@dataclass
class Hook:
    event: str
    command: str
    matcher: str = ""
    timeout: float = _DEFAULT_TIMEOUT

    def matches(self, tool_name: str | None) -> bool:
        if not self.matcher:
            return True
        if tool_name is None:
            return False
        try:
            return re.search(self.matcher, tool_name) is not None
        except re.error:
            _logger.warning("hook matcher %r is not a valid regex; "
                            "skipping hook", self.matcher)
            return False


@dataclass
class HookResult:
    blocked: bool = False
    message: str = ""
    additional_context: str = ""
    ran: int = 0


class HookRunner:
    """Runs configured hooks for lifecycle events. Never raises."""

    def __init__(self, config: Any, workspace: Path | str | None = None) -> None:
        self.config = config
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self._hooks: dict[str, list[Hook]] = {event: [] for event in EVENTS}
        self._load()

    # ------------------------------------------------------------ config

    def _load(self) -> None:
        try:
            raw = self.config.get("hooks") if self.config is not None else None
        except Exception:  # noqa: BLE001 - config must never break hooks
            raw = None
        if not isinstance(raw, dict):
            return
        for event, entries in raw.items():
            if event not in self._hooks or not isinstance(entries, list):
                continue
            for entry in entries:
                hook = self._parse(event, entry)
                if hook is not None:
                    self._hooks[event].append(hook)

    @staticmethod
    def _parse(event: str, entry: Any) -> Hook | None:
        if isinstance(entry, str):
            entry = {"command": entry}
        if not isinstance(entry, dict):
            return None
        command = entry.get("command")
        if not command or not isinstance(command, str):
            return None
        try:
            timeout = float(entry.get("timeout") or _DEFAULT_TIMEOUT)
        except (TypeError, ValueError):
            timeout = _DEFAULT_TIMEOUT
        return Hook(event=event, command=command,
                    matcher=str(entry.get("matcher") or ""),
                    timeout=max(0.1, timeout))

    def list_hooks(self) -> dict[str, list[Hook]]:
        """Configured hooks by event (for /hooks display)."""
        return {event: list(hooks) for event, hooks in self._hooks.items()
                if hooks}

    def has_hooks(self, event: str) -> bool:
        return bool(self._hooks.get(event))

    # -------------------------------------------------------------- run

    async def run(self, event: str, payload: dict | None = None) -> HookResult:
        """Fire every matching hook for ``event``; aggregate the result.

        Hooks run sequentially in config order. A block stops later
        hooks for that event (the action is already refused).
        """
        result = HookResult()
        hooks = self._hooks.get(event) or []
        if not hooks:
            return result
        payload = dict(payload or {})
        payload.setdefault("event", event)
        payload.setdefault("cwd", str(self.workspace))
        tool_name = payload.get("tool_name")
        contexts: list[str] = []
        for hook in hooks:
            if not hook.matches(tool_name):
                continue
            outcome = await self._run_one(hook, payload)
            result.ran += 1
            if outcome.additional_context:
                contexts.append(outcome.additional_context)
            if outcome.blocked:
                result.blocked = True
                result.message = outcome.message
                break
        result.additional_context = "\n".join(contexts)
        if result.blocked:
            audit("hook-blocked", hook_event=event, tool=tool_name,
                  detail=result.message[:200])
        return result

    async def _run_one(self, hook: Hook, payload: dict) -> HookResult:
        env = {**os.environ,
               "DAEMON_HOOK_EVENT": hook.event,
               "DAEMON_WORKSPACE": str(self.workspace)}
        if payload.get("tool_name"):
            env["DAEMON_TOOL_NAME"] = str(payload["tool_name"])
        try:
            process = await asyncio.create_subprocess_shell(
                hook.command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.workspace), env=env)
            stdout, stderr = await asyncio.wait_for(
                process.communicate(json.dumps(payload).encode()),
                timeout=hook.timeout)
        except TimeoutError:
            _logger.warning("hook timed out after %ss: %s",
                            hook.timeout, hook.command)
            try:
                process.kill()
                await process.wait()
            except Exception:  # noqa: BLE001
                pass
            return HookResult()
        except (OSError, ValueError) as exc:
            _logger.warning("hook failed to start (%s): %s",
                            exc, hook.command)
            return HookResult()

        out = stdout.decode("utf-8", errors="replace").strip()
        err = stderr.decode("utf-8", errors="replace").strip()
        if process.returncode == 2:
            return HookResult(blocked=True,
                              message=err or out or "blocked by hook")
        if process.returncode != 0:
            _logger.warning("hook exited %s (ignored): %s",
                            process.returncode, err[:200] or hook.command)
            return HookResult()
        if out.startswith("{"):
            try:
                data = json.loads(out)
            except json.JSONDecodeError:
                data = None
            if isinstance(data, dict):
                if data.get("decision") == "block":
                    return HookResult(
                        blocked=True,
                        message=str(data.get("reason") or "blocked by hook"))
                context = data.get("additionalContext") or \
                    data.get("additional_context") or ""
                return HookResult(additional_context=str(context))
        return HookResult(additional_context=out)
