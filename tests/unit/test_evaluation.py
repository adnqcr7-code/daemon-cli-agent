import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from daemon.cli import main
from daemon.evaluation import (
    _check_files,
    _load_tasks,
    _parse_target,
    _verify_command,
    load_task_file,
    run_evaluations,
)
from daemon.providers.demo import DEMO_MODEL_ID

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEMO_TASKS = _REPO_ROOT / "daemon" / "evals" / "demo_tasks.json"
_TASKS = _REPO_ROOT / "daemon" / "evals" / "tasks.json"


def test_target_accepts_profile_and_active_profile():
    assert _parse_target("anthropic#work=claude-sonnet") == (
        "anthropic#work", "claude-sonnet")
    assert _parse_target("=gemma4:e4b") == (None, "gemma4:e4b")


def test_target_requires_model_separator():
    with pytest.raises(ValueError, match="PROFILE=MODEL_ID"):
        _parse_target("claude-sonnet")


def test_task_file_must_have_tasks(tmp_path):
    task_file = tmp_path / "tasks.json"
    task_file.write_text(json.dumps({"tasks": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty"):
        _load_tasks(task_file)


def test_file_check_rejects_paths_outside_workspace(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("should not be read", encoding="utf-8")
    checks = _check_files(tmp_path, {"../outside.txt": "should not be read"})
    assert checks == [{
        "path": "../outside.txt",
        "passed": False,
        "expected": "should not be read",
    }]


def test_verification_uses_the_current_python(tmp_path):
    result = _verify_command(tmp_path, ["{python}", "-c", "print('verified')"])
    assert result is not None
    assert result["passed"]
    assert "verified" in result["output"]


def test_load_task_file_returns_kind_metadata(tmp_path):
    task_file = tmp_path / "tasks.json"
    task_file.write_text(json.dumps({
        "kind": "workflow",
        "note": "scripted smoke tests",
        "tasks": [{
            "id": "t1", "prompt": "p", "fixture": "fixtures/t1",
            "kind": "workflow",
            "checks": {"files_contain": {"a.py": "x"}},
        }],
    }), encoding="utf-8")
    loaded = load_task_file(task_file)
    assert loaded["kind"] == "workflow"
    assert loaded["note"] == "scripted smoke tests"
    assert loaded["tasks"][0]["kind"] == "workflow"
    # _load_tasks keeps its old list-returning shape for existing callers.
    assert [task["id"] for task in _load_tasks(task_file)] == ["t1"]


def test_load_task_file_defaults_to_coding(tmp_path):
    task_file = tmp_path / "tasks.json"
    task_file.write_text(json.dumps({"tasks": [{
        "id": "t1", "prompt": "p", "fixture": "fixtures/t1",
        "checks": {"files_contain": {"a.py": "x"}},
    }]}), encoding="utf-8")
    assert load_task_file(task_file)["kind"] == "coding"


def test_packaged_coding_suite_has_kind_and_twenty_plus_tasks():
    loaded = load_task_file(_TASKS)
    assert loaded["kind"] == "coding"
    assert len(loaded["tasks"]) >= 20
    assert all(task.get("kind") == "coding" for task in loaded["tasks"])
    assert {task.get("language", "python") for task in loaded["tasks"]} == {
        "python", "javascript"}


def test_packaged_workflow_suites_are_labelled_workflow():
    for path in (_DEMO_TASKS,
                 _REPO_ROOT / "daemon" / "evals" / "v090_tasks.json"):
        loaded = load_task_file(path)
        assert loaded["kind"] == "workflow"
        assert "does not measure model intelligence" in (loaded["note"] or "")
        assert all(task.get("kind") == "workflow"
                   for task in loaded["tasks"])


def test_eval_demo_target_reports_workflow_kind_and_report_fields(home):
    report = run_evaluations((f"demo={DEMO_MODEL_ID}",),
                             task_file=_DEMO_TASKS)
    assert report["suite_kind"] == "workflow"
    assert report["summary"] == {"passed": 1, "strict_passed": 1,
                                  "total": 1, "pass_rate": 1.0}
    run = report["runs"][0]
    assert run["kind"] == "workflow"
    assert run["passed"] is True
    assert isinstance(run["elapsed_s"], float)
    # The scripted demo provider reports zero token usage and zero cost.
    assert run["tokens"] == 0
    assert run["cost_usd"] == 0
    assert run["retries"] == 0
    assert run["rails_fired"] == {
        "checkpoint": True, "verification": True, "subagent": False}
    timing = run["timing"]
    assert set(timing) == {"setup_s", "provider_s", "tool_s",
                           "verification_s", "checkpoint_s", "total_s"}
    assert isinstance(timing["verification_s"], float)
    assert timing["total_s"] == run["elapsed_s"]
    # P0-3: the runtime now reports its phases (setup covers the
    # context build before the first provider call); nulls only when a
    # payload carries no timing dict.
    assert isinstance(timing["setup_s"], float) and timing["setup_s"] >= 0
    assert isinstance(timing["provider_s"], float)
    assert isinstance(timing["tool_s"], float)
    assert isinstance(timing["checkpoint_s"], float)


def test_eval_report_option_writes_json_with_required_fields(home, tmp_path):
    report_path = tmp_path / "report.json"
    result = CliRunner().invoke(main, [
        "eval", "--target", f"demo={DEMO_MODEL_ID}",
        "--tasks", str(_DEMO_TASKS), "--report", str(report_path)])
    assert result.exit_code == 0, result.output
    assert "Suite kind: workflow" in result.output + result.stderr
    assert "does not measure model intelligence" in result.output + result.stderr
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["suite_kind"] == "workflow"
    run = report["runs"][0]
    for field in ("passed", "elapsed_s", "tokens", "cost_usd", "retries",
                  "rails_fired", "timing", "kind"):
        assert field in run, field
    assert run["rails_fired"] == {
        "checkpoint": True, "verification": True, "subagent": False}


def test_eval_output_alias_still_writes_report(home, tmp_path):
    report_path = tmp_path / "report.json"
    result = CliRunner().invoke(main, [
        "eval", "--target", f"demo={DEMO_MODEL_ID}",
        "--tasks", str(_DEMO_TASKS), "--output", str(report_path)])
    assert result.exit_code == 0, result.output
    assert json.loads(report_path.read_text(encoding="utf-8"))["summary"]["total"] == 1


def test_eval_report_and_output_conflict_errors(home, tmp_path):
    result = CliRunner().invoke(main, [
        "eval", "--target", f"demo={DEMO_MODEL_ID}",
        "--tasks", str(_DEMO_TASKS),
        "--output", str(tmp_path / "a.json"),
        "--report", str(tmp_path / "b.json")])
    assert result.exit_code != 0
    assert "--output" in result.output and "--report" in result.output


def test_eval_report_and_output_same_path_ok(home, tmp_path):
    report_path = tmp_path / "report.json"
    result = CliRunner().invoke(main, [
        "eval", "--target", f"demo={DEMO_MODEL_ID}",
        "--tasks", str(_DEMO_TASKS),
        "--output", str(report_path), "--report", str(report_path)])
    assert result.exit_code == 0, result.output
    assert report_path.is_file()


def test_new_task_fixture_fails_before_and_passes_after(tmp_path):
    # fix-off-by-one-page, verified without any live model: the shipped
    # fixture fails, the intended minimal fix passes.
    fixture = _REPO_ROOT / "daemon" / "evals" / "fixtures" / "fix-off-by-one-page"
    work = tmp_path / "work"
    shutil.copytree(fixture, work)
    before = _verify_command(work, ["{python}", "-m", "pytest", "-q"])
    assert before is not None and before["passed"] is False
    (work / "src" / "pager.py").write_text(
        "def page(items, number, size):\n"
        "    return items[(number - 1) * size:number * size]\n",
        encoding="utf-8")
    after = _verify_command(work, ["{python}", "-m", "pytest", "-q"])
    assert after is not None and after["passed"] is True
    checks = _check_files(work, {"src/pager.py":
        "return items[(number - 1) * size:number * size]"})
    assert checks == [{"path": "src/pager.py", "passed": True,
                       "expected": "return items[(number - 1) * size:number * size]"}]
