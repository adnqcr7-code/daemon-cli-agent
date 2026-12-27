"""Repeatable repository-task evaluations for configured providers and models."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

_PACKAGE_ROOT = Path(__file__).resolve().parent
_REPO_ROOT = _PACKAGE_ROOT.parent
_DEFAULT_TASKS = _PACKAGE_ROOT / "evals" / "tasks.json"


def run_evaluations(
    targets: tuple[str, ...],
    *,
    task_file: Path = _DEFAULT_TASKS,
) -> dict[str, Any]:
    """Run each benchmark task against each ``profile=model`` target."""
    if not targets:
        raise ValueError("Provide at least one --target PROFILE=MODEL_ID.")
    task_file_data = load_task_file(task_file)
    tasks = task_file_data["tasks"]
    parsed_targets = [_parse_target(target) for target in targets]
    runs: list[dict[str, Any]] = []

    for profile, model in parsed_targets:
        quota_dead = False
        for task in tasks:
            if quota_dead:
                runs.append({"task": task.get("id"), "kind": task_file_data["kind"],
                             "model": model, "passed": False,
                             "strict_passed": False,
                             "tests_passed": None, "skipped": True,
                             "error": "skipped: provider quota exhausted",
                             "elapsed_s": 0})
                continue
            run = _run_task(profile, model, task, task_file.parent,
                            task_file_data["kind"])
            runs.append(run)
            error = (run.get("error") or "").lower()
            if "free daily limit" in error or "quota" in error:
                quota_dead = True

    passed = sum(1 for run in runs if run["passed"])
    strict_passed = sum(1 for run in runs if run.get("strict_passed"))
    return {
        "suite_kind": task_file_data["kind"],
        "suite_note": task_file_data["note"],
        "runs": runs,
        "summary": {
            "passed": passed,
            "strict_passed": strict_passed,
            "total": len(runs),
            "pass_rate": passed / len(runs) if runs else 0.0,
        },
    }


def load_task_file(path: Path) -> dict[str, Any]:
    """Load an evaluation task file with its top-level kind metadata.

    Returns ``{"kind": ..., "note": ..., "tasks": [...]}``. ``kind`` is
    ``"coding"`` for real model-intelligence tasks and ``"workflow"``
    for scripted smoke tests; it defaults to ``"coding"`` when the file
    carries no kind metadata, and to a task's own ``kind`` when the
    file-level kind is absent but all tasks agree on one.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot load evaluation tasks from {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object with a 'tasks' array.")
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError(f"{path} must contain a non-empty 'tasks' array.")
    for task in tasks:
        if not isinstance(task, dict) or not all(
                isinstance(task.get(key), str) and task[key]
                for key in ("id", "prompt", "fixture")):
            raise ValueError("Each evaluation task needs id, prompt, and fixture strings.")
        if not isinstance(task.get("checks"), dict):
            raise ValueError(f"Task '{task['id']}' needs a checks object.")
        expected = task["checks"].get("files_contain", {})
        if not isinstance(expected, dict) or not all(
                isinstance(path, str) and isinstance(content, str)
                for path, content in expected.items()):
            raise ValueError(
                f"Task '{task['id']}' files_contain must map paths to strings.")
        kind = task.get("kind")
        if kind is not None and not isinstance(kind, str):
            raise ValueError(f"Task '{task['id']}' kind must be a string.")
    file_kind = data.get("kind")
    if file_kind is not None and not isinstance(file_kind, str):
        raise ValueError(f"{path} top-level 'kind' must be a string.")
    task_kinds = {task.get("kind") for task in tasks if task.get("kind")}
    kind = file_kind or (task_kinds.pop() if len(task_kinds) == 1 else None) or "coding"
    note = data.get("note")
    if note is not None and not isinstance(note, str):
        raise ValueError(f"{path} top-level 'note' must be a string.")
    return {"kind": kind, "note": note, "tasks": tasks}


def _load_tasks(path: Path) -> list[dict[str, Any]]:
    return load_task_file(path)["tasks"]


def _parse_target(value: str) -> tuple[str | None, str]:
    if "=" not in value:
        raise ValueError(
            f"Invalid target {value!r}; use CREDENTIAL_PROFILE=MODEL_ID.")
    profile, model = value.split("=", 1)
    if not model.strip():
        raise ValueError(f"Invalid target {value!r}; model id cannot be empty.")
    return profile.strip() or None, model.strip()


def _run_task(
    profile: str | None,
    model: str,
    task: dict[str, Any],
    task_root: Path,
    suite_kind: str = "coding",
) -> dict[str, Any]:
    fixture = (task_root / task["fixture"]).resolve()
    if not fixture.is_dir() or not fixture.is_relative_to(task_root.resolve()):
        raise ValueError(f"Task fixture must be a directory under {task_root}: {task['fixture']}")

    with tempfile.TemporaryDirectory(prefix=f"daemon-eval-{task['id']}-") as temp:
        workspace = Path(temp) / "workspace"
        shutil.copytree(fixture, workspace)
        command = [
            sys.executable, "-m", "daemon.cli", "run", task["prompt"],
            "--workspace", str(workspace), "--model", model, "--yes", "--json",
        ]
        if profile:
            command.extend(["--profile", profile])
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command, cwd=_REPO_ROOT, capture_output=True, text=True,
                timeout=float(task.get("timeout_seconds",
                          os.environ.get("DAEMON_EVAL_TASK_TIMEOUT", 240))),
                check=False)
            elapsed = time.perf_counter() - started
            payload = _parse_run_output(completed.stdout)
            error = completed.stderr.strip() or payload.get("error")
        except (OSError, subprocess.TimeoutExpired) as exc:
            elapsed = time.perf_counter() - started
            payload = {}
            error = (f"Agent run timed out after {exc.timeout} seconds."
                     if isinstance(exc, subprocess.TimeoutExpired) else str(exc))
            completed = None

        checks = task["checks"]
        file_checks = _check_files(workspace, checks.get("files_contain", {}))
        verification_started = time.perf_counter()
        verification = _verify_command(workspace, task.get("verify"))
        verification_s = round(time.perf_counter() - verification_started, 3)
        strict_passed = (
            completed is not None
            and completed.returncode == 0
            and bool(payload.get("ok"))
            and all(item["passed"] for item in file_checks)
            and (verification is None or verification["passed"])
        )
        # A correct fix in different words still passes the task's
        # own tests; the exact-string file check is reported
        # separately as strict_passed, not used to fail good code.
        passed = strict_passed or bool(
            verification and verification["passed"]
            and completed is not None and completed.returncode == 0)
        return {
            "task": task["id"],
            "kind": task.get("kind") or suite_kind,
            "provider": payload.get("provider"),
            "model": payload.get("model", model),
            "passed": passed,
            "strict_passed": strict_passed,
            "tests_passed": verification["passed"] if verification else None,
            "file_checks": file_checks,
            "tool_calls": payload.get("tool_calls"),
            "permission_prompts": payload.get("permission_prompts"),
            "usage": payload.get("usage"),
            # Total tokens from the run payload's usage, else null: the
            # usage dict reports input_tokens/output_tokens (see
            # providers/types.py Usage.to_json); no token count is invented
            # when the payload carries none (e.g. the scripted demo).
            "tokens": _total_tokens(payload.get("usage")),
            "cost_usd": payload.get("cost_usd"),
            # The run payload carries no retry count; 0 unless it reports one.
            "retries": payload.get("retries") if isinstance(
                payload.get("retries"), int) else 0,
            "rails_fired": _rails_fired(payload),
            "timing": _timing(payload, verification_s, elapsed),
            "agent_duration_s": payload.get("duration_s"),
            "elapsed_s": round(elapsed, 3),
            "error": error if not passed else None,
            "text": payload.get("text", ""),
        }


def _total_tokens(usage: Any) -> int | None:
    if not isinstance(usage, dict):
        return None
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    if isinstance(input_tokens, int) and isinstance(output_tokens, int):
        return input_tokens + output_tokens
    return None


def _rails_fired(payload: dict[str, Any]) -> dict[str, bool]:
    """Which safety rails fired during the run, derived from its payload.

    - ``verification``: the runtime's enforced post-turn verification
      ran — ``daemon run`` sets a non-empty ``verification`` summary
      only when files changed and verification ran (see
      ``agent/runtime.py`` ``_verify_changed_files``); empty when
      nothing changed or verification is disabled.
    - ``checkpoint``: every file-write tool snapshots the file through
      the checkpoint manager before modifying it (see
      ``tools/fs.py`` ``_checkpoint``), so any run that changed files
      fired the checkpoint rail.
    - ``subagent``: the ``daemon run`` JSON payload carries no subagent
      signal, so this is False unless the payload reports
      ``subagent_calls``. It stays False rather than guessed.
    """
    files_changed = payload.get("files_changed")
    return {
        "checkpoint": bool(files_changed),
        "verification": bool(payload.get("verification")),
        "subagent": bool(payload.get("subagent_calls")),
    }


def _timing(payload: dict[str, Any], verification_s: float,
            elapsed: float) -> dict[str, float | None]:
    """Per-phase wall-clock breakdown.

    ``verification_s`` is measured here around the eval's own verify
    command and ``total_s`` is the whole task wall clock. The other
    phases come from the runtime payload's ``timing`` object when
    ``daemon run --json`` reports it (P0-3: runtime.py measures
    setup/provider/tool/checkpoint with time.perf_counter()); keys the
    payload does not report stay null (never invented).
    """
    reported = payload.get("timing")
    reported = reported if isinstance(reported, dict) else {}
    return {
        "setup_s": _timing_value(reported, "setup_s"),
        "provider_s": _timing_value(reported, "provider_s"),
        "tool_s": _timing_value(reported, "tool_s"),
        "verification_s": verification_s,
        "checkpoint_s": _timing_value(reported, "checkpoint_s"),
        "total_s": round(elapsed, 3),
    }


def _timing_value(reported: dict[str, Any], key: str) -> float | None:
    value = reported.get(key)
    return float(value) if isinstance(value, (int, float)) else None


def _parse_run_output(stdout: str) -> dict[str, Any]:
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return {"error": stdout.strip() or "daemon run returned no JSON output"}
    return payload if isinstance(payload, dict) else {}


def _check_files(workspace: Path, expected: dict[str, str]) -> list[dict[str, Any]]:
    checks = []
    for relative, expected_text in expected.items():
        path = (workspace / relative).resolve()
        safe = path.is_relative_to(workspace.resolve())
        actual = path.read_text(encoding="utf-8", errors="replace") if safe and path.is_file() else ""
        checks.append({
            "path": relative,
            "passed": safe and expected_text in actual,
            "expected": expected_text,
        })
    return checks


def _verify_command(workspace: Path, command: list[str] | None) -> dict[str, Any] | None:
    if command is None:
        return None
    if not isinstance(command, list) or not command or not all(
            isinstance(part, str) for part in command):
        raise ValueError("Task verify must be a non-empty command argument array.")
    command = [sys.executable if part == "{python}" else part for part in command]
    started = time.perf_counter()
    try:
        result = subprocess.run(
            command, cwd=workspace, capture_output=True, text=True,
            timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "passed": False,
            "command": command,
            "returncode": None,
            "output": str(exc),
            "elapsed_s": round(time.perf_counter() - started, 3),
        }
    return {
        "passed": result.returncode == 0,
        "command": command,
        "returncode": result.returncode,
        "output": (result.stdout + result.stderr)[-8000:],
        "elapsed_s": round(time.perf_counter() - started, 3),
    }
