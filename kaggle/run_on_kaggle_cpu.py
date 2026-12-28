"""SECONDARY route: run the DAEMON head-to-head comparison in a Kaggle notebook (CPU).

This spends YOUR OWN provider key (stored as a Kaggle secret), NOT the
Kaggle Benchmarks AI $ quota. Prefer ``kaggle/tasks/daemon_head_to_head.py``
(Benchmarks, Model Proxy) — use this script only if Benchmarks cannot
run for some reason.

Usage inside a Kaggle notebook (CPU is enough — DAEMON evals are CPU
work calling a model API; GPU only matters for running an open model
locally):

    1. Add a Kaggle secret holding your provider key, e.g. OPENAI_API_KEY.
    2. Run:
           python run_on_kaggle_cpu.py --provider openai \\
               --key-env OPENAI_API_KEY --model gpt-5-mini --tasks all

    --tasks takes a comma list of task ids from daemon/evals/tasks.json,
    or "all" (22 tasks), or defaults to the first 3 (cost guard).

What it does: clones the DAEMON repo (DAEMON_REF, default
``eval-hardening`` — must be pushed), pip-installs it, stores the key
with ``daemon auth add --env <KEY_ENV>`` (the key is read from the
environment, never pasted on a command line), then runs
``python -m daemon.compare`` and leaves ``daemon-comparison.json`` in
the working directory. Download it from the notebook output.

NOT run live here: no Kaggle credentials were available to this agent.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_URL = os.environ.get("DAEMON_REPO", "https://github.com/adnqcr7-code/daemon-cli-agent")
REPO_REF = os.environ.get("DAEMON_REF", "eval-hardening")
DEFAULT_TASK_IDS = ("repair-addition", "handle-empty-input", "fix-off-by-one-page")


def _run(command: list[str], *, cwd: Path | None = None) -> None:
    print(f"+ {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, check=False)
    print(result.stdout, flush=True)
    if result.returncode != 0:
        raise SystemExit(f"Command failed ({result.returncode}):\n{result.stdout}{result.stderr}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the DAEMON head-to-head comparison in a "
        "Kaggle CPU notebook with your own provider key."
    )
    parser.add_argument(
        "--provider", required=True, help="Provider id, e.g. openai, anthropic, deepseek"
    )
    parser.add_argument(
        "--key-env", required=True, help="Env var holding the key (Kaggle secret name)"
    )
    parser.add_argument("--model", required=True, help="Model id to test")
    parser.add_argument(
        "--tasks",
        default=",".join(DEFAULT_TASK_IDS),
        help='Comma task ids, "all", or default first 3',
    )
    parser.add_argument("--repo-dir", type=Path, default=Path("/tmp/daemon-cli-agent"))
    parser.add_argument("--report", type=Path, default=Path("daemon-comparison.json"))
    args = parser.parse_args(argv)

    if not os.environ.get(args.key_env):
        raise SystemExit(f"{args.key_env} is not set — add it as a Kaggle secret first.")
    repo_dir = args.repo_dir
    if not (repo_dir / "daemon" / "compare.py").is_file():
        _run(["git", "clone", "--depth", "1", "--branch", REPO_REF, REPO_URL, str(repo_dir)])
    _run([sys.executable, "-m", "pip", "install", "-q", "-e", str(repo_dir)])
    _run(
        [
            sys.executable,
            "-m",
            "daemon.cli",
            "auth",
            "add",
            "--provider",
            args.provider,
            "--env",
            args.key_env,
            "--no-verify",
        ]
    )
    task_file = repo_dir / "daemon" / "evals" / "tasks.json"
    if args.tasks.strip().lower() != "all":
        data = json.loads(task_file.read_text(encoding="utf-8"))
        ids = [part.strip() for part in args.tasks.split(",") if part.strip()]
        subset = Path("/tmp/tasks-subset.json")
        subset.write_text(
            json.dumps(
                {
                    "kind": data.get("kind", "coding"),
                    "note": data.get("note"),
                    "tasks": [task for task in data["tasks"] if task["id"] in ids],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        task_file = subset
    _run(
        [
            sys.executable,
            "-m",
            "daemon.compare",
            "--target",
            f"{args.provider}={args.model}",
            "--tasks",
            str(task_file),
            "--report",
            str(args.report),
        ],
        cwd=repo_dir,
    )
    print(f"Comparison report: {args.report}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
