import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from daemon.cli import main
from daemon.compare import (
    CONFIGS,
    build_config_task_file,
    find_regressions,
    run_comparison,
    summarize_config,
)
from daemon.evaluation import load_task_file
from daemon.providers.demo import DEMO_MODEL_ID

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEMO_TASKS = _REPO_ROOT / "daemon" / "evals" / "demo_tasks.json"


def test_config_table_states_exactly_what_is_disabled():
    # rails-off disables only what v1.0.0 lets you switch off.
    # Checkpoints are deliberately NOT in the list: there is no
    # flag or config key for them, so they still fire.
    assert CONFIGS["rails-on"]["disabled"] == []
    assert CONFIGS["rails-off"]["disabled"] == ["verification", "sandbox.shell"]
    assert "checkpoints" not in CONFIGS["rails-off"]["disabled"]
    assert "tools" in CONFIGS["bare"]["disabled"]
    for config_id, meta in CONFIGS.items():
        assert meta["label"] and meta["description"]


def test_build_config_task_file_writes_project_config(tmp_path):
    for config_id, expect_verification in (
        ("rails-on", "enabled = true"),
        ("rails-off", "enabled = false"),
    ):
        derived = build_config_task_file(_DEMO_TASKS, config_id, tmp_path / config_id)
        loaded = load_task_file(derived)
        assert [task["id"] for task in loaded["tasks"]] == ["demo-docstring"]
        assert loaded["kind"] == "workflow"
        fixture = tmp_path / config_id / "fixtures" / "demo-docstring"
        assert (fixture / "greeter.py").is_file()
        config_text = (fixture / ".daemon" / "config.toml").read_text(encoding="utf-8")
        assert expect_verification in config_text
    off_text = (
        tmp_path / "rails-off" / "fixtures" / "demo-docstring" / ".daemon" / "config.toml"
    ).read_text(encoding="utf-8")
    assert "shell = false" in off_text


def test_build_config_task_file_rejects_bare(tmp_path):
    with pytest.raises(ValueError, match="no daemon process"):
        build_config_task_file(_DEMO_TASKS, "bare", tmp_path)


def test_summarize_and_regressions_are_plain_aggregates():
    result = {
        "runs": [
            {
                "task": "a",
                "passed": True,
                "elapsed_s": 1.5,
                "cost_usd": 0.02,
                "rails_fired": {"checkpoint": True, "verification": True, "subagent": False},
            },
            {
                "task": "b",
                "passed": False,
                "elapsed_s": 2.5,
                "cost_usd": None,
                "rails_fired": {"checkpoint": False, "verification": False, "subagent": False},
            },
        ],
        "summary": {"passed": 1, "total": 2, "pass_rate": 0.5},
    }
    summary = summarize_config(result)
    assert summary["total_time_s"] == 4.0
    assert summary["total_cost_usd"] == 0.02
    assert summary["rails_fired"] == {"checkpoint": 1, "verification": 1, "subagent": 0}
    assert find_regressions(
        {
            "rails-on": {"runs": result["runs"]},
            "bare": {"runs": [{"task": "a", "passed": False}, {"task": "b", "passed": False}]},
        }
    ) == [{"task": "a", "passed_in": ["rails-on"], "failed_in": ["bare"]}]
    assert (
        find_regressions(
            {
                "rails-on": {"runs": [{"task": "a", "passed": True}]},
                "rails-off": {"runs": [{"task": "a", "passed": True}]},
            }
        )
        == []
    )


def test_compare_demo_target_all_three_configs(home):
    report = run_comparison(f"demo={DEMO_MODEL_ID}", task_file=_DEMO_TASKS)
    assert report["target"] == f"demo={DEMO_MODEL_ID}"
    assert report["suite_kind"] == "workflow"
    assert set(report["configs"]) == {"rails-on", "rails-off", "bare"}
    for config_id in ("rails-on", "rails-off", "bare"):
        entry = report["configs"][config_id]
        assert entry["label"] and entry["description"]
        assert entry["summary"]["total"] == 1
        assert isinstance(entry["summary"]["total_time_s"], float)
        assert set(entry["summary"]["rails_fired"]) == {"checkpoint", "verification", "subagent"}
    # The scripted demo edits the file through the real harness, so
    # both daemon configs pass — but only rails-on fires verification.
    assert report["configs"]["rails-on"]["summary"] == {
        "passed": 1,
        "total": 1,
        "pass_rate": 1.0,
        "total_time_s": report["configs"]["rails-on"]["summary"]["total_time_s"],
        "total_cost_usd": 0,
        "rails_fired": {"checkpoint": 1, "verification": 1, "subagent": 0},
    }
    assert report["configs"]["rails-off"]["summary"]["passed"] == 1
    assert report["configs"]["rails-off"]["summary"]["rails_fired"] == {
        "checkpoint": 1,
        "verification": 0,
        "subagent": 0,
    }
    assert report["configs"]["rails-off"]["sandbox_shell"] is False
    # Bare never touches the fixture, so the file check fails — the
    # expected 0, recorded with its diagnostic, not hidden.
    bare = report["configs"]["bare"]
    assert bare["summary"]["passed"] == 0
    assert bare["summary"]["total_cost_usd"] is None
    bare_run = bare["runs"][0]
    assert bare_run["passed"] is False
    assert bare_run["tool_calls"] == 0
    assert bare_run["rails_fired"] == {
        "checkpoint": False,
        "verification": False,
        "subagent": False,
    }
    assert bare_run["answer_mentions_expected"] == {"greeter.py": False}
    assert isinstance(bare_run["text"], str)
    assert report["regressions"] == [
        {
            "task": "demo-docstring",
            "passed_in": ["rails-off", "rails-on"],
            "failed_in": ["bare"],
        }
    ]
    assert report["notes"]


def test_compare_subset_configs(home):
    report = run_comparison(f"demo={DEMO_MODEL_ID}", task_file=_DEMO_TASKS, configs=("bare",))
    assert set(report["configs"]) == {"bare"}
    assert report["regressions"] == []


def test_compare_rejects_unknown_config():
    with pytest.raises(ValueError, match="Unknown compare config"):
        run_comparison(f"demo={DEMO_MODEL_ID}", task_file=_DEMO_TASKS, configs=("rails-on", "nope"))


def test_compare_cli_writes_report(home, tmp_path):
    report_path = tmp_path / "comparison.json"
    result = CliRunner().invoke(
        main,
        [
            "compare",
            "--target",
            f"demo={DEMO_MODEL_ID}",
            "--tasks",
            str(_DEMO_TASKS),
            "--report",
            str(report_path),
        ],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert set(report["configs"]) == {"rails-on", "rails-off", "bare"}
    assert report["configs"]["rails-on"]["summary"]["passed"] == 1
    assert report["configs"]["bare"]["summary"]["passed"] == 0


def test_compare_cli_rejects_unknown_config(home):
    result = CliRunner().invoke(
        main,
        [
            "compare",
            "--target",
            f"demo={DEMO_MODEL_ID}",
            "--tasks",
            str(_DEMO_TASKS),
            "--configs",
            "bare,nope",
        ],
    )
    assert result.exit_code != 0
    assert "Unknown compare config" in result.output
