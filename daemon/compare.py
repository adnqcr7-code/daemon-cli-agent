"""Head-to-head harness comparison: same tasks, same model, three configs.

Configs (identical model, prompts, task files and timeouts throughout):

- ``rails-on`` — the default ``daemon run``: post-turn verification on,
  checkpointed writes on, worktree off (``run_evaluations`` never passes
  ``--worktree``), sandbox as the user's config says (off by default in
  v1.0.0; see ``docs/security.md``). Nothing is disabled.
- ``rails-off`` — the same daemon run with every rail that v1.0.0 lets
  you switch off, switched off, via a project config file
  (``<fixture>/.daemon/config.toml``) baked into a throwaway copy of
  each fixture: ``verification.enabled = false`` and
  ``sandbox.shell = false``. What is NOT disabled, because v1.0.0 has
  no switch for it, is checkpointing: ``context.build_context`` always
  creates a ``CheckpointManager`` and every file-write tool snapshots
  through it, so checkpoints still fire in ``rails-off`` — the report
  says so instead of pretending otherwise. Worktree stays off, as in
  ``rails-on``. The permission engine also stays on: ``--yes`` only
  answers prompts, it does not remove the gates.
- ``bare`` — a single direct provider completion per task: the task
  prompt, no tools, no repo context, no file edits. The model's text
  is scored with the SAME file checks and verify command as the daemon
  runs, against an untouched copy of the fixture — so ``bare`` is
  expected to score 0 on file-edit tasks (the fixtures ship failing
  code and the model never touches it). That 0 is the honest baseline,
  not a bug: it measures what the raw model alone contributes. The
  report also records, as a diagnostic only (never a pass),
  ``answer_mentions_expected``: whether the bare reply text contains
  each expected file snippet. The bare output is NEVER applied to the
  workspace to make it look better; if anyone wants that variant, it
  must be a separate, labelled config.

The two daemon configs reuse :func:`daemon.evaluation.run_evaluations`
— the runner is not reimplemented. The only new work is preparing a
per-config derived task file (fixture copies carrying the config) and
scoring ``bare`` with the evaluation module's own file/verify helpers.

Usage::

    python -m daemon.compare --target PROFILE=MODEL_ID \\
        [--tasks daemon/evals/tasks.json] [--report comparison.json]
    daemon compare --target PROFILE=MODEL_ID [--tasks ...] [--report ...]

``--target`` takes the same ``PROFILE=MODEL_ID`` form as ``daemon
eval`` (``demo=demo-scripted`` runs the scripted demo provider with
no key). The report is one JSON object: per-config pass rate, total
time, total cost, rails-fired counts, and per-task regressions (tasks
passing in one config but failing in another).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from .config import Config
from .evaluation import (
    _check_files,
    _verify_command,
    load_task_file,
    run_evaluations,
)

_DEFAULT_TASKS = Path(__file__).resolve().parent / "evals" / "tasks.json"

# What each config disables, in the report's own words. ``rails-off``
# lists only what is actually switched off — checkpoints are absent
# from this list on purpose (see the module docstring).
CONFIGS: dict[str, dict[str, Any]] = {
    "rails-on": {
        "label": "Daemon, rails on (default run)",
        "description": (
            "Default `daemon run`: verification on, checkpoints on, "
            "sandbox as configured (off by default), no worktree."
        ),
        "disabled": [],
        "config_toml": (
            "# rails-on: explicit defaults, nothing disabled.\n[verification]\nenabled = true\n"
        ),
    },
    "rails-off": {
        "label": "Daemon, rails off (minimal)",
        "description": (
            "Same daemon run with verification and sandbox forced off "
            "via project config. Checkpoints CANNOT be disabled in "
            "v1.0.0 (no flag or config key) and still fire; worktree "
            "stays off, as in rails-on; permission gates stay on."
        ),
        "disabled": ["verification", "sandbox.shell"],
        "config_toml": (
            "# rails-off: every rail v1.0.0 lets you switch off, off.\n"
            "[verification]\n"
            "enabled = false\n"
            "[sandbox]\n"
            "shell = false\n"
        ),
    },
    "bare": {
        "label": "Bare model (one completion, no tools)",
        "description": (
            "One direct provider completion per task: prompt only, no "
            "tools, no repo context, no file edits. Scored with the "
            "same file checks on an untouched fixture copy; expected "
            "to score 0 on file-edit tasks. Output is never applied."
        ),
        "disabled": ["tools", "file edits", "verification", "checkpoints", "worktree", "sandbox"],
        "config_toml": None,
    },
}

_CONFIG_ORDER = ("rails-on", "rails-off", "bare")


def build_config_task_file(
    task_file: Path,
    config_id: str,
    workdir: Path,
) -> Path:
    """Copy a task file's fixtures into ``workdir`` carrying a config.

    Each fixture is mirrored under ``workdir`` (same relative paths as
    in the original task file) with the config's
    ``.daemon/config.toml`` written inside it, so the ``daemon run``
    subprocesses spawned by :func:`run_evaluations` pick the config
    up through the normal project-config layer. Returns the derived
    task file path. ``bare`` has no daemon run, so it needs no derived
    file — passing it here raises :class:`ValueError`.
    """
    if config_id not in CONFIGS:
        raise ValueError(
            f"Unknown compare config {config_id!r}; expected one of {sorted(CONFIGS)}."
        )
    config_toml = CONFIGS[config_id]["config_toml"]
    if config_toml is None:
        raise ValueError(
            f"Config {config_id!r} runs no daemon process and has no derived task file."
        )
    loaded = load_task_file(task_file)
    task_root = task_file.resolve().parent
    derived_tasks: list[dict[str, Any]] = []
    for task in loaded["tasks"]:
        fixture_src = (task_root / task["fixture"]).resolve()
        if not fixture_src.is_dir() or not fixture_src.is_relative_to(task_root):
            raise ValueError(
                f"Task fixture must be a directory under {task_root}: {task['fixture']}"
            )
        fixture_dest = workdir / task["fixture"]
        shutil.copytree(fixture_src, fixture_dest)
        config_dir = fixture_dest / ".daemon"
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "config.toml").write_text(config_toml, encoding="utf-8")
        derived_tasks.append(dict(task))
    derived = workdir / "tasks.json"
    derived.write_text(
        json.dumps(
            {
                "kind": loaded["kind"],
                "note": loaded["note"],
                "tasks": derived_tasks,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return derived


def summarize_config(result: dict[str, Any]) -> dict[str, Any]:
    """Per-config aggregates over one ``run_evaluations``-shaped result."""
    runs = result["runs"]
    total_cost = [run["cost_usd"] for run in runs if isinstance(run.get("cost_usd"), (int, float))]
    rails_fired = {
        rail: sum(1 for run in runs if run.get("rails_fired", {}).get(rail))
        for rail in ("checkpoint", "verification", "subagent")
    }
    return {
        "passed": result["summary"]["passed"],
        "total": result["summary"]["total"],
        "pass_rate": result["summary"]["pass_rate"],
        "total_time_s": round(float(sum(run.get("elapsed_s") or 0 for run in runs)), 3),
        "total_cost_usd": round(sum(total_cost), 6) if total_cost else None,
        "rails_fired": rails_fired,
    }


def find_regressions(
    configs: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Tasks passing in one config but failing in another, per task id."""
    by_task: dict[str, dict[str, bool]] = {}
    for config_id, result in configs.items():
        for run in result["runs"]:
            by_task.setdefault(run["task"], {})[config_id] = bool(run["passed"])
    regressions = []
    for task_id in sorted(by_task):
        verdicts = by_task[task_id]
        passed_in = sorted(c for c, ok in verdicts.items() if ok)
        failed_in = sorted(c for c, ok in verdicts.items() if not ok)
        if passed_in and failed_in:
            regressions.append(
                {
                    "task": task_id,
                    "passed_in": passed_in,
                    "failed_in": failed_in,
                }
            )
    return regressions


def run_comparison(
    target: str,
    *,
    task_file: Path = _DEFAULT_TASKS,
    configs: tuple[str, ...] = _CONFIG_ORDER,
) -> dict[str, Any]:
    """Run the same task set under each config; return the report dict.

    ``target`` is ``PROFILE=MODEL_ID`` as in ``daemon eval``. Unknown
    config names raise :class:`ValueError` before anything runs.
    """
    for config_id in configs:
        if config_id not in CONFIGS:
            raise ValueError(
                f"Unknown compare config {config_id!r}; expected one of {sorted(CONFIGS)}."
            )
    loaded = load_task_file(task_file)
    sandbox_configured = bool(Config.load().get("sandbox.shell", False))
    results: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="daemon-compare-") as temp:
        workdir = Path(temp)
        for config_id in configs:
            meta = CONFIGS[config_id]
            if config_id == "bare":
                result = _run_bare(target, task_file)
            else:
                derived = build_config_task_file(task_file, config_id, workdir / config_id)
                result = run_evaluations((target,), task_file=derived)
            results[config_id] = {
                "label": meta["label"],
                "description": meta["description"],
                "disabled": list(meta["disabled"]),
                # Sandbox truth, per config: rails-on inherits the
                # user's setting (default off); rails-off forces it
                # off; bare never runs a shell.
                "sandbox_shell": (
                    False if config_id in ("rails-off", "bare") else sandbox_configured
                ),
                "config_toml": meta["config_toml"],
                "runs": result["runs"],
                "summary": summarize_config(result),
            }
    return {
        "target": target,
        "task_file": str(task_file),
        "suite_kind": loaded["kind"],
        "suite_note": loaded["note"],
        "generated_by": "daemon.compare",
        "configs": results,
        "regressions": find_regressions(
            {cid: {"runs": entry["runs"]} for cid, entry in results.items()}
        ),
        "notes": [
            "rails-on and rails-off reuse daemon.evaluation.run_evaluations; "
            "only the per-config project config differs.",
            "Checkpoints have no off switch in v1.0.0 and still fire in "
            "rails-off (see daemon/compare.py).",
            "bare is one direct completion with no tools; its output is "
            "never applied to the workspace, so 0 on file-edit tasks is "
            "the expected baseline, not a failure of the comparison.",
            "bare cost_usd is null: no pricing data is invented for a "
            "direct completion (daemon runs report their own cost).",
        ],
    }


# -- bare config -----------------------------------------------------------


def _parse_target(value: str) -> tuple[str | None, str]:
    if "=" not in value:
        raise ValueError(f"Invalid target {value!r}; use PROFILE=MODEL_ID.")
    profile, model = value.split("=", 1)
    if not model.strip():
        raise ValueError(f"Invalid target {value!r}; model id cannot be empty.")
    return profile.strip() or None, model.strip()


def _resolve_adapter(profile: str | None):
    """Adapter for a target profile — same resolution as a daemon run.

    ``demo`` is the scripted built-in; a missing profile means the
    active stored profile (as in ``daemon run``); anything else goes
    through the stored credential profiles, including custom
    OpenAI-compatible endpoints (a profile created with
    ``daemon auth add --base-url ...``).
    """
    from .providers import AdapterRegistry, provider_by_id
    from .providers.demo import DemoAdapter
    from .providers.registry import custom_descriptor

    if profile == "demo":
        return DemoAdapter(provider_by_id("demo"))
    from .auth.manager import AuthManager

    manager = AuthManager()
    stored = manager.store.get(profile) if profile else manager.store.active()
    if stored is None:
        raise ValueError(
            f"No credential profile {profile!r} exists"
            if profile
            else "No credential profile is configured. "
            "Run 'daemon auth list' to see configured profiles."
        )
    key = manager.store.resolve_key(stored)
    descriptor = provider_by_id(stored.provider) or custom_descriptor(
        "Custom endpoint", stored.endpoint or ""
    )
    return AdapterRegistry().create(descriptor, api_key=key, endpoint=stored.endpoint)


def _run_bare(target: str, task_file: Path) -> dict[str, Any]:
    """One direct completion per task; score it like an eval run."""
    profile, model = _parse_target(target)
    loaded = load_task_file(task_file)
    task_root = task_file.resolve().parent
    adapter = _resolve_adapter(profile)
    runs: list[dict[str, Any]] = []
    try:
        for task in loaded["tasks"]:
            runs.append(_run_bare_task(adapter, model, task, task_root, loaded["kind"]))
    finally:
        asyncio.run(adapter.close())
    passed = sum(1 for run in runs if run["passed"])
    return {
        "suite_kind": loaded["kind"],
        "suite_note": loaded["note"],
        "runs": runs,
        "summary": {
            "passed": passed,
            "total": len(runs),
            "pass_rate": passed / len(runs) if runs else 0.0,
        },
    }


def _run_bare_task(
    adapter, model: str, task: dict[str, Any], task_root: Path, suite_kind: str
) -> dict[str, Any]:
    """Single completion for one task, scored on an untouched fixture."""

    fixture = (task_root / task["fixture"]).resolve()
    if not fixture.is_dir() or not fixture.is_relative_to(task_root.resolve()):
        raise ValueError(f"Task fixture must be a directory under {task_root}: {task['fixture']}")
    timeout_s = float(task.get("timeout_seconds", 1800))
    with tempfile.TemporaryDirectory(prefix=f"daemon-bare-{task['id']}-") as temp:
        workspace = Path(temp) / "workspace"
        shutil.copytree(fixture, workspace)
        started = time.perf_counter()
        try:
            text, usage = asyncio.run(_complete_once(adapter, model, task["prompt"], timeout_s))
            elapsed = time.perf_counter() - started
            error = None
        except TimeoutError as exc:
            text, usage = "", None
            elapsed = time.perf_counter() - started
            error = f"Bare completion timed out after {timeout_s} seconds: {exc}"
        except Exception as exc:  # noqa: BLE001 - a failed bare call is a failed task
            text, usage = "", None
            elapsed = time.perf_counter() - started
            error = str(exc)
        checks = _check_files(workspace, task["checks"].get("files_contain", {}))
        verification_started = time.perf_counter()
        verification = _verify_command(workspace, task.get("verify"))
        verification_s = round(time.perf_counter() - verification_started, 3)
        passed = (
            error is None
            and all(item["passed"] for item in checks)
            and (verification is None or verification["passed"])
        )
        expected = task["checks"].get("files_contain", {})
        return {
            "task": task["id"],
            "kind": task.get("kind") or suite_kind,
            "provider": getattr(adapter, "id", None),
            "model": model,
            "passed": passed,
            "tests_passed": verification["passed"] if verification else None,
            "file_checks": checks,
            "tool_calls": 0,
            "permission_prompts": 0,
            "usage": usage,
            "tokens": (
                usage.get("input_tokens", 0) + usage.get("output_tokens", 0) if usage else None
            ),
            "cost_usd": None,
            "retries": 0,
            "rails_fired": {"checkpoint": False, "verification": False, "subagent": False},
            "timing": {
                "setup_s": None,
                "provider_s": round(elapsed, 3),
                "tool_s": None,
                "verification_s": verification_s,
                "checkpoint_s": None,
                "total_s": round(elapsed, 3),
            },
            "agent_duration_s": None,
            "elapsed_s": round(elapsed, 3),
            "error": error if not passed else None,
            "text": text,
            # Diagnostic only: whether the reply text mentions the
            # expected snippets. Never a pass — the files are untouched.
            "answer_mentions_expected": {
                path: snippet in text for path, snippet in expected.items()
            },
        }


async def _complete_once(
    adapter, model: str, prompt: str, timeout_s: float
) -> tuple[str, dict[str, Any] | None]:
    """One completion, no tools; returns (text, usage dict or None)."""
    from .providers import ChatRequest, Message

    async def _collect() -> tuple[str, dict[str, Any] | None]:
        request = ChatRequest(
            model=model,
            messages=[Message(role="user", text=prompt)],
            stream=False,
        )
        text_parts: list[str] = []
        usage: dict[str, Any] | None = None
        async for event in adapter.chat(request):
            if event.kind == "text" and event.text:
                text_parts.append(event.text)
            elif event.kind == "usage" and event.usage is not None:
                usage = event.usage.to_json()
        return "".join(text_parts), usage

    return await asyncio.wait_for(_collect(), timeout=timeout_s)


# -- entry points ------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """``python -m daemon.compare`` entry point; returns an exit code."""
    parser = argparse.ArgumentParser(
        prog="daemon.compare",
        description="Run the same eval tasks under rails-on, rails-off "
        "and bare-model configs and emit one comparison JSON.",
    )
    parser.add_argument(
        "--target",
        required=True,
        help="PROFILE=MODEL_ID, as in `daemon eval` (demo=demo-scripted needs no key)",
    )
    parser.add_argument(
        "--tasks", type=Path, default=_DEFAULT_TASKS, help="Evaluation task JSON file"
    )
    parser.add_argument(
        "--report",
        "--output",
        dest="report",
        type=Path,
        default=None,
        help="Write the comparison JSON here",
    )
    parser.add_argument(
        "--configs",
        default=",".join(_CONFIG_ORDER),
        help="Comma-separated subset of rails-on,rails-off,bare",
    )
    args = parser.parse_args(argv)
    configs = tuple(part.strip() for part in args.configs.split(",") if part.strip())
    if not configs:
        parser.error("--configs names no config.")
    report = run_comparison(args.target, task_file=args.tasks, configs=configs)
    rendered = json.dumps(report, indent=2)
    if args.report is not None:
        args.report.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
