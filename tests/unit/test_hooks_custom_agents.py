"""Hooks + custom subagents."""

import asyncio
import sys

from daemon.config import Config
from daemon.custom_agents import load_custom_agents
from daemon.hooks import HookRunner

PY = sys.executable


def _config(hooks=None):
    data = {"hooks": hooks} if hooks is not None else {}
    return Config(data, user_path=None, project_path=None)


def _run(runner, event, payload=None):
    return asyncio.run(runner.run(event, payload or {}))


# ------------------------------------------------------------------ hooks

def test_no_config_no_hooks_no_crash(tmp_path):
    runner = HookRunner(_config(), tmp_path)
    result = _run(runner, "PreToolUse", {"tool_name": "write_file"})
    assert not result.blocked and result.ran == 0
    assert runner.list_hooks() == {}
    # garbage config shapes are ignored, never fatal
    runner = HookRunner(_config({"PreToolUse": "nope", "Bogus": []}),
                        tmp_path)
    assert runner.list_hooks() == {}


def test_matcher_regex_selects_tools(tmp_path):
    runner = HookRunner(_config({"PreToolUse": [
        {"matcher": "write_file|edit_file",
         "command": f"{PY} -c \"import sys; sys.exit(2)\""},
    ]}), tmp_path)
    assert _run(runner, "PreToolUse",
                {"tool_name": "read_file"}).ran == 0
    blocked = _run(runner, "PreToolUse", {"tool_name": "edit_file"})
    assert blocked.blocked and blocked.ran == 1


def test_exit2_blocks_with_stderr_message(tmp_path):
    runner = HookRunner(_config({"PreToolUse": [
        {"command": f"{PY} -c \"import sys; "
                    "print('no writes on fridays', file=sys.stderr); "
                    "sys.exit(2)\""},
    ]}), tmp_path)
    result = _run(runner, "PreToolUse", {"tool_name": "write_file"})
    assert result.blocked
    assert "no writes on fridays" in result.message


def test_json_block_and_additional_context(tmp_path):
    runner = HookRunner(_config({
        "UserPromptSubmit": [
            {"command": f"{PY} -c \"print('plain context line')\""},
            {"command": f"{PY} -c \"import json; print(json.dumps("
                        "{'additionalContext': 'json context'}))\""},
        ],
        "Stop": [
            {"command": f"{PY} -c \"import json; print(json.dumps("
                        "{'decision': 'block', 'reason': 'tests red'}))\""},
        ],
    }), tmp_path)
    result = _run(runner, "UserPromptSubmit", {"prompt": "hi"})
    assert not result.blocked
    assert "plain context line" in result.additional_context
    assert "json context" in result.additional_context
    stopped = _run(runner, "Stop")
    assert stopped.blocked and stopped.message == "tests red"


def test_payload_on_stdin_and_env(tmp_path):
    script = (
        "import json,os,sys; data=json.load(sys.stdin); "
        "print(data['tool_name'] + '/' + os.environ['DAEMON_HOOK_EVENT'])")
    runner = HookRunner(_config({"PostToolUse": [
        {"command": f"{PY} -c \"{script}\""},
    ]}), tmp_path)
    result = _run(runner, "PostToolUse",
                  {"tool_name": "write_file",
                   "tool_input": {"path": "a.py"}})
    assert result.additional_context == "write_file/PostToolUse"


def test_failing_and_slow_hooks_never_block_or_crash(tmp_path):
    runner = HookRunner(_config({"PreToolUse": [
        {"command": f"{PY} -c \"import sys; sys.exit(1)\""},
        {"command": f"{PY} -c \"import time; time.sleep(5)\"",
         "timeout": 0.2},
        {"command": "definitely-not-a-real-binary-xyz"},
    ]}), tmp_path)
    result = _run(runner, "PreToolUse", {"tool_name": "write_file"})
    assert not result.blocked
    assert result.ran == 3


def test_list_hooks_for_display(tmp_path):
    runner = HookRunner(_config({
        "PreToolUse": [{"matcher": "write.*", "command": "true"}],
        "SessionStart": ["echo hi"],
    }), tmp_path)
    listed = runner.list_hooks()
    assert set(listed) == {"PreToolUse", "SessionStart"}
    assert listed["PreToolUse"][0].matcher == "write.*"
    assert listed["SessionStart"][0].command == "echo hi"


# ----------------------------------------------------------- custom agents

def _write_agent(directory, filename, text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_text(text, encoding="utf-8")


def test_load_user_and_project_agents(tmp_path):
    home, workspace = tmp_path / "home", tmp_path / "ws"
    _write_agent(home / "agents", "sql-reviewer.md",
                 "---\nname: sql-reviewer\n"
                 "description: Reviews SQL\n"
                 "tools: read_file, search_files\n"
                 "model: some-model\nread_only: true\n---\n"
                 "You review SQL migrations.")
    _write_agent(workspace / ".daemon" / "agents", "docs.md",
                 "---\ndescription: Writes docs\n---\nYou write docs.")
    agents = load_custom_agents(workspace, home)
    assert set(agents) == {"sql-reviewer", "docs"}
    sql = agents["sql-reviewer"]
    assert sql.tools == ["read_file", "search_files"]
    assert sql.model == "some-model"
    assert sql.read_only is True
    assert sql.source == "user"
    assert "review SQL" in sql.prompt
    docs = agents["docs"]  # name defaults to file stem
    assert docs.tools is None and docs.model is None
    assert docs.read_only is False and docs.source == "project"
    assert agents.warnings == []


def test_project_overrides_user(tmp_path):
    home, workspace = tmp_path / "home", tmp_path / "ws"
    _write_agent(home / "agents", "reviewer.md",
                 "---\nname: reviewer\n---\nUser version.")
    _write_agent(workspace / ".daemon" / "agents", "reviewer.md",
                 "---\nname: reviewer\n---\nProject version.")
    agents = load_custom_agents(workspace, home)
    assert agents["reviewer"].prompt == "Project version."
    assert agents["reviewer"].source == "project"


def test_malformed_agents_skipped_with_warnings(tmp_path):
    home, workspace = tmp_path / "home", tmp_path / "ws"
    _write_agent(home / "agents", "empty.md", "---\nname: empty\n---\n")
    _write_agent(home / "agents", "unclosed.md",
                 "---\nname: unclosed\nbody without closing fence")
    _write_agent(home / "agents", "badline.md",
                 "---\nthis is not frontmatter\n---\nBody.")
    _write_agent(home / "agents", "good.md", "---\nname: good\n---\nOk.")
    agents = load_custom_agents(workspace, home)
    assert set(agents) == {"good"}
    assert len(agents.warnings) == 3


def test_missing_directories_are_fine(tmp_path):
    agents = load_custom_agents(tmp_path / "nope", tmp_path / "also-nope")
    assert agents == {} and agents.warnings == []
