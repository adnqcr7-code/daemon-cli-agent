"""DAEMON head-to-head comparison as a Kaggle Benchmarks task.

PRIMARY route for running DAEMON evals on Kaggle (see ``kaggle/README.md``).

What this file is
-----------------
A ``kaggle_benchmarks`` task (SDK 0.6.3 — decorator, ``llm.prompt`` and
``ModelProxy`` behaviour verified against the installed
``kaggle-benchmarks`` 0.6.3 wheel, not guessed) that runs the DAEMON
head-to-head comparison — ``rails-on`` vs ``rails-off`` vs ``bare`` —
against the P0-2 real coding suite (``daemon/evals/tasks.json``) on a
frontier model reached through the Kaggle Model Proxy.

How the DAEMON harness reaches the model
----------------------------------------
The honest design question: a kbench task runs on Kaggle infra with
the Model Proxy, so the DAEMON harness inside it must point DAEMON at
the proxy as an OpenAI-compatible endpoint. That wiring EXISTS and is
verified from the SDK source (``kaggle/model_proxy.py``): the proxy's
OpenAI client uses base URL ``MODEL_PROXY_URL + "/openapi"`` with a
Bearer ``MODEL_PROXY_API_KEY``. DAEMON's OpenAI-compatible adapter
speaks exactly that dialect (``/chat/completions``), and a stored
profile holds the custom endpoint, so the task does::

    daemon auth add --label kaggle --env MODEL_PROXY_API_KEY \\
        --base-url "$MODEL_PROXY_URL/openapi" --no-verify

``--env`` reads the key from the environment (it never lands on a
command line) and ``--no-verify`` skips the ``GET /models`` probe,
whose support on the proxy is unverified. The profile id is
``custom#kaggle`` and the compare target is
``custom#kaggle=<model>``, where ``<model>`` comes from ``LLM_DEFAULT``
(set by ``kaggle b t run -m <model>`` — ``load_default_model()`` in
the SDK reads exactly that variable).

The full comparison then runs as ``python -m daemon.compare`` in a
subprocess — the same code as local runs, not a reimplementation.

Cost cap (AI quota: $10/day, $100/month — see ``kaggle/README.md``)
------------------------------------------------------------------
``MAX_COMPLETION_TOKENS = 2048`` caps the expensive side of every
completion. Default task subset is the FIRST 3 tasks only
(``DAEMON_TASKS`` env var overrides with a comma list, or ``all``).
Rough estimate, NOT a guarantee — prices vary by model: one daemon
run is ~2k input tokens + <=2048 output tokens, so at ~$3/MTok in /
~$15/MTok out a run costs ~$0.04; the 3-task default is 9 runs
(~$0.35) and the full 22-task suite is 66 runs (~$2.60). Check
``kaggle b quota`` before and after a run.

Fallback if the proxy env vars are absent on infra
--------------------------------------------------
``kbench.llm`` is constructed at import from ``MODEL_PROXY_URL`` /
``MODEL_PROXY_API_KEY``, so in a working run those variables are
present and the full comparison runs. If they are ever absent (the
one unverified assumption here — the SDK never promises them to a
task function, it only needs them to build ``llm``), the task does
NOT fake the daemon configs: it records them as ``not_run`` with the
reason, runs the ``bare`` config through ``kbench.llm.prompt`` (one
completion per task, same cap), scores it with DAEMON's own
file/verify helpers, and still writes the comparison JSON. The JSON
itself says which configs actually ran.

Requirements / what was NOT run live
-------------------------------------
* The ``eval-hardening`` branch must be PUSHED first (or
  ``DAEMON_REPO``/``DAEMON_REF`` pointed at a pushed ref): this file
  is uploaded alone by ``kaggle b t push`` and clones the repo at run
  time. Default ref is ``eval-hardening``.
* Kaggle infra itself was NOT run live here — no Kaggle credentials
  were available to this agent. This file was syntax-checked
  (``python -m py_compile``) and its comparison logic was verified
  locally with the demo provider (see ``kaggle/README.md``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

try:
    import kaggle_benchmarks as kbench
except ImportError:  # local dry-run without the SDK installed
    kbench = None  # type: ignore[assignment]

# -- cost cap: $10/day AI quota (see module docstring) ---------------------
MAX_COMPLETION_TOKENS = 2048
DEFAULT_TASK_IDS = ("repair-addition", "handle-empty-input", "fix-off-by-one-page")

REPO_URL = os.environ.get("DAEMON_REPO", "https://github.com/adnqcr7-code/daemon-cli-agent")
REPO_REF = os.environ.get("DAEMON_REF", "eval-hardening")
WORK_DIR = Path(os.environ.get("DAEMON_WORK_DIR", "/tmp/daemon-compare"))


def _run(
    command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    print(f"+ {' '.join(command)}", flush=True)
    return subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True, check=False)


def _ensure_repo() -> Path:
    """Clone the DAEMON repo (at DAEMON_REF) and pip-install it."""
    repo_dir = WORK_DIR / "daemon-cli-agent"
    if (repo_dir / "daemon" / "compare.py").is_file():
        print(f"Reusing repo at {repo_dir}", flush=True)
        return repo_dir
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    result = _run(["git", "clone", "--depth", "1", "--branch", REPO_REF, REPO_URL, str(repo_dir)])
    if result.returncode != 0:
        raise RuntimeError(
            f"Could not clone {REPO_URL}@{REPO_REF} (is the "
            f"{REPO_REF!r} branch pushed?). git said:\n"
            f"{result.stdout}{result.stderr}"
        )
    result = _run([sys.executable, "-m", "pip", "install", "-q", "-e", str(repo_dir)])
    if result.returncode != 0:
        raise RuntimeError(f"pip install of DAEMON failed:\n{result.stdout}{result.stderr}")
    return repo_dir


def _select_tasks(repo_dir: Path) -> Path:
    """Write the task subset (DAEMON_TASKS or the 3-task default)."""
    task_file = repo_dir / "daemon" / "evals" / "tasks.json"
    data = json.loads(task_file.read_text(encoding="utf-8"))
    wanted = os.environ.get("DAEMON_TASKS", "").strip()
    if wanted and wanted.lower() != "all":
        ids = [part.strip() for part in wanted.split(",") if part.strip()]
    else:
        ids = list(DEFAULT_TASK_IDS) if not wanted else [task["id"] for task in data["tasks"]]
    selected = [task for task in data["tasks"] if task["id"] in ids]
    missing = sorted(set(ids) - {task["id"] for task in selected})
    if missing:
        raise RuntimeError(f"Unknown task ids in DAEMON_TASKS: {missing}")
    if not selected:
        raise RuntimeError("No tasks selected.")
    subset = WORK_DIR / "tasks-subset.json"
    subset.write_text(
        json.dumps(
            {
                "kind": data.get("kind", "coding"),
                "note": data.get("note"),
                "tasks": selected,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Selected {len(selected)} task(s): {[task['id'] for task in selected]}", flush=True)
    return subset


def _model_id() -> str:
    """Model under test: -m sets LLM_DEFAULT (see module docstring)."""
    model = os.environ.get("LLM_DEFAULT") or os.environ.get("DAEMON_MODEL")
    if not model:
        raise RuntimeError(
            "No model id: pass -m <model> to `kaggle b t run` (sets "
            "LLM_DEFAULT) or set DAEMON_MODEL."
        )
    return model


def _run_full_comparison(repo_dir: Path, subset: Path, model: str) -> Path:
    """Point DAEMON at the Model Proxy and run daemon.compare."""
    proxy_url = os.environ["MODEL_PROXY_URL"].rstrip("/")
    base_url = f"{proxy_url}/openapi"  # SDK ModelProxy: URL + "/openapi"
    env = dict(os.environ)
    result = _run(
        [
            sys.executable,
            "-m",
            "daemon.cli",
            "auth",
            "add",
            "--label",
            "kaggle",
            "--env",
            "MODEL_PROXY_API_KEY",
            "--base-url",
            base_url,
            "--no-verify",
        ],
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"daemon auth add for the Model Proxy failed:\n{result.stdout}{result.stderr}"
        )
    print(f"Stored profile custom#kaggle -> {base_url} (key from $MODEL_PROXY_API_KEY)", flush=True)
    report = WORK_DIR / f"daemon-comparison-{model}.json"
    result = _run(
        [
            sys.executable,
            "-m",
            "daemon.compare",
            "--target",
            f"custom#kaggle={model}",
            "--tasks",
            str(subset),
            "--report",
            str(report),
        ],
        cwd=repo_dir,
        env=env,
    )
    print(result.stdout, flush=True)
    if result.returncode != 0:
        raise RuntimeError(f"daemon.compare failed:\n{result.stdout}{result.stderr}")
    return report


def _run_bare_only(repo_dir: Path, subset: Path) -> Path:
    """Fallback: bare config via kbench.llm; daemon configs not_run.

    Used ONLY when the proxy env vars are absent on infra. The daemon
    configs are recorded as not run with the reason — never faked.
    """
    sys.path.insert(0, str(repo_dir))
    import shutil
    import tempfile
    import time

    from daemon.evaluation import _check_files, _verify_command, load_task_file

    loaded = load_task_file(subset)
    task_root = subset.resolve().parent
    runs: list[dict] = []
    for task in loaded["tasks"]:
        fixture = (task_root / task["fixture"]).resolve()
        with tempfile.TemporaryDirectory(prefix=f"daemon-bare-{task['id']}-") as temp:
            workspace = Path(temp) / "workspace"
            shutil.copytree(fixture, workspace)
            started = time.perf_counter()
            text = kbench.llm.prompt(
                task["prompt"],
                extra_api_params={"max_completion_tokens": MAX_COMPLETION_TOKENS},
            )
            elapsed = round(time.perf_counter() - started, 3)
            checks = _check_files(workspace, task["checks"].get("files_contain", {}))
            verification = _verify_command(workspace, task.get("verify"))
            expected = task["checks"].get("files_contain", {})
            runs.append(
                {
                    "task": task["id"],
                    "kind": task.get("kind") or loaded["kind"],
                    "passed": bool(
                        all(item["passed"] for item in checks)
                        and (verification is None or verification["passed"])
                    ),
                    "file_checks": checks,
                    "tool_calls": 0,
                    "elapsed_s": elapsed,
                    "cost_usd": None,
                    "tokens": None,
                    "text": text,
                    "answer_mentions_expected": {
                        path: snippet in text for path, snippet in expected.items()
                    },
                }
            )
    passed = sum(1 for run in runs if run["passed"])
    report = WORK_DIR / "daemon-comparison-bare-only.json"
    report.write_text(
        json.dumps(
            {
                "target": "proxy-unavailable (bare via kbench.llm)",
                "task_file": str(subset),
                "suite_kind": loaded["kind"],
                "generated_by": "kaggle/tasks/daemon_head_to_head.py (bare-only)",
                "configs": {
                    "rails-on": {
                        "not_run": "MODEL_PROXY_URL/MODEL_PROXY_API_KEY absent on Kaggle infra"
                    },
                    "rails-off": {
                        "not_run": "MODEL_PROXY_URL/MODEL_PROXY_API_KEY absent on Kaggle infra"
                    },
                    "bare": {
                        "runs": runs,
                        "summary": {
                            "passed": passed,
                            "total": len(runs),
                            "pass_rate": passed / len(runs) if runs else 0.0,
                        },
                    },
                },
                "regressions": [],
                "notes": [
                    "Daemon configs not run: proxy env vars absent; "
                    "bare ran via kbench.llm.prompt with "
                    f"max_completion_tokens={MAX_COMPLETION_TOKENS}."
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return report


def run_head_to_head() -> Path:
    """Clone, wire the proxy, run the comparison, return the report path."""
    repo_dir = _ensure_repo()
    subset = _select_tasks(repo_dir)
    model = _model_id()
    if "MODEL_PROXY_URL" in os.environ and "MODEL_PROXY_API_KEY" in os.environ:
        report = _run_full_comparison(repo_dir, subset, model)
    else:
        print(
            "WARNING: MODEL_PROXY_URL/MODEL_PROXY_API_KEY absent — "
            "daemon configs will be recorded as not_run and only the "
            "bare config runs via kbench.llm.",
            flush=True,
        )
        report = _run_bare_only(repo_dir, subset)
    print(f"Comparison report: {report}", flush=True)
    return report


if kbench is not None:

    @kbench.task(
        name="Daemon Head To Head",
        description="Same coding tasks, same model: DAEMON rails-on vs "
        "rails-off vs bare completion, via the Kaggle Model Proxy.",
    )
    def daemon_head_to_head():
        """Run the DAEMON head-to-head comparison on Kaggle infra.

        Pass = the comparison ran to completion and wrote its JSON
        report (the report itself holds the per-config pass rates —
        a bare-model 0 is the expected baseline, not a task failure).
        """
        run_head_to_head()


if __name__ == "__main__":
    # Local dry-run (no Kaggle): needs the repo + a real target in env.
    # With the demo provider this exercises the comparison path only
    # via daemon.compare directly — see kaggle/README.md.
    print(
        "Local entry point: run the comparison with daemon.compare, e.g.\n"
        "  python -m daemon.compare --target demo=demo-scripted \\\n"
        "      --tasks daemon/evals/demo_tasks.json --report /tmp/c.json",
        flush=True,
    )
    raise SystemExit(0)
