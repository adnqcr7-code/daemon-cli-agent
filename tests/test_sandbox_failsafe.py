"""P0-1: sandbox fail-safe — shell tool must never run silently unsandboxed.

When ``sandbox.shell`` is requested but no sandbox backend is available,
the shell tool is DISABLED unless the user explicitly opted in
(``--allow-unsandboxed-shell`` / ``DAEMON_ALLOW_UNSANDBOXED=1``), in which
case it proceeds unsandboxed with exactly one stderr warning. ``--no-shell``
disables the shell tool even when a backend IS present. Doctor reports the
backend, the shell-tool state and the classifier mode.

No backend is simulated by monkeypatching ``select_backend`` /
``sandbox_status`` — bubblewrap is never uninstalled.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from click.testing import CliRunner

import daemon.sandbox as sandbox_module
import daemon.sandbox_backends as backends_module
from daemon.cli import main
from daemon.config import Config
from daemon.doctor import run_doctor
from daemon.errors import ToolError
from daemon.sandbox import (
    UNSANDBOXED_WARNING,
    SandboxStatus,
    resolve_shell_policy,
)
from daemon.tools.base import ToolContext
from daemon.tools.shell import RunCommandTool


def _config(enabled: bool = True) -> Config:
    return Config({"sandbox": {"shell": enabled}},
                  user_path=None, project_path=None)


@pytest.fixture(autouse=True)
def _reset_policy_warning(monkeypatch):
    """The once-per-process warning must be observable in every test."""
    monkeypatch.setattr(sandbox_module, "_policy_warned", set())
    monkeypatch.delenv("DAEMON_ALLOW_UNSANDBOXED", raising=False)
    yield
    monkeypatch.setattr(sandbox_module, "_policy_warned", set())


@pytest.fixture
def no_backend(monkeypatch):
    """Simulate a host with no sandbox backend at all."""
    monkeypatch.setattr(backends_module, "select_backend",
                        lambda config=None: None)
    monkeypatch.setattr(
        sandbox_module, "sandbox_status",
        lambda config=None: SandboxStatus(
            enabled=True, level="unavailable",
            reason="bwrap (bubblewrap) not on PATH"))


def _run_tool(config: Config, workspace: Path, command: str = "echo hi"):
    ctx = ToolContext(workspace, config)
    return asyncio.run(RunCommandTool().run({"command": command}, ctx))


def _rows(report, name: str):
    return [row for row in report.rows if row[1] == name]


# ------------------------------------------------------------ (a) fail-closed


def test_no_backend_no_optin_shell_disabled(no_backend):
    policy = resolve_shell_policy(_config(True))
    assert policy.backend_available is False
    assert policy.backend_name is None
    assert policy.shell_enabled is False
    assert policy.warning == UNSANDBOXED_WARNING
    assert "--allow-unsandboxed-shell" in policy.refusal
    assert "DAEMON_ALLOW_UNSANDBOXED=1" in policy.refusal


def test_no_backend_no_optin_tool_refuses_and_warns_once(
        tmp_path, no_backend, capsys):
    with pytest.raises(ToolError, match="allow-unsandboxed-shell"):
        _run_tool(_config(True), tmp_path)
    # The refusal is actionable; the warning went to stderr exactly once.
    captured = capsys.readouterr()
    assert captured.err.count(UNSANDBOXED_WARNING) == 1
    with pytest.raises(ToolError, match="DAEMON_ALLOW_UNSANDBOXED=1"):
        _run_tool(_config(True), tmp_path)
    assert capsys.readouterr().err.count(UNSANDBOXED_WARNING) == 0


def test_no_backend_no_optin_context_unregisters_shell(
        tmp_path, home, workspace, no_backend, capsys):
    from daemon.context import build_context

    ctx = build_context(workspace=workspace, config=_config(True),
                        interactive=False, profile_id="demo")
    try:
        assert ctx.shell_policy is not None
        assert ctx.shell_policy.shell_enabled is False
        assert "run_command" not in ctx.registry.names()
        assert UNSANDBOXED_WARNING in capsys.readouterr().err
    finally:
        ctx.close()


# ------------------------------------------------- (b) explicit opt-in


def test_no_backend_flag_optin_proceeds_unsandboxed_with_warning(
        tmp_path, no_backend, capsys):
    policy = resolve_shell_policy(_config(True), allow_unsandboxed=True)
    assert policy.shell_enabled is True
    assert policy.allow_unsandboxed is True
    assert policy.warning == UNSANDBOXED_WARNING
    config = _config(True)
    config.shell_policy = policy  # what build_context attaches
    output = _run_tool(config, tmp_path)
    assert not output.is_error
    assert "hi" in output.content
    assert capsys.readouterr().err.count(UNSANDBOXED_WARNING) == 1


def test_no_backend_env_optin_proceeds_unsandboxed(
        tmp_path, no_backend, monkeypatch, capsys):
    monkeypatch.setenv("DAEMON_ALLOW_UNSANDBOXED", "1")
    policy = resolve_shell_policy(_config(True))
    assert policy.shell_enabled is True
    assert policy.allow_unsandboxed is True
    output = _run_tool(_config(True), tmp_path)
    assert not output.is_error
    assert "hi" in output.content
    assert capsys.readouterr().err.count(UNSANDBOXED_WARNING) == 1


def test_no_backend_flag_optin_context_keeps_shell(
        home, workspace, no_backend):
    from daemon.context import build_context

    ctx = build_context(workspace=workspace, config=_config(True),
                        interactive=False, profile_id="demo",
                        allow_unsandboxed_shell=True)
    try:
        assert ctx.shell_policy.shell_enabled is True
        assert "run_command" in ctx.registry.names()
    finally:
        ctx.close()


# ------------------------------------------------------------ (c) --no-shell


def test_no_shell_disables_shell_even_with_backend(tmp_path):
    # No monkeypatching here: the real backend on this host is used.
    policy = resolve_shell_policy(_config(True), no_shell=True)
    assert policy.shell_enabled is False
    assert policy.warning is None  # explicit choice: no warning needed
    assert "--no-shell" in policy.refusal
    with pytest.raises(ToolError, match="--no-shell"):
        config = _config(True)
        config.shell_policy = policy
        _run_tool(config, tmp_path)


def test_no_shell_context_unregisters_shell(home, workspace):
    from daemon.context import build_context

    ctx = build_context(workspace=workspace, config=_config(True),
                        interactive=False, profile_id="demo",
                        no_shell=True)
    try:
        assert ctx.shell_policy.shell_enabled is False
        assert "run_command" not in ctx.registry.names()
    finally:
        ctx.close()


def test_run_and_demo_expose_shell_flags():
    runner = CliRunner()
    for args in (["run", "--help"], ["demo", "--help"]):
        result = runner.invoke(main, args)
        assert result.exit_code == 0, result.output
        assert "--allow-unsandboxed-shell" in result.output
        assert "--no-shell" in result.output


def test_cli_demo_no_shell_completes_without_shell_tool(
        home, workspace):
    """`daemon demo --no-shell` still completes a file task (the demo
    provider reads/edits files, never shells out)."""
    runner = CliRunner()
    result = runner.invoke(main, ["demo", "--no-shell", "Fix bug.py",
                                  "-w", str(workspace)])
    assert result.exit_code == 0, result.output
    assert "run_command" not in result.output


# ------------------------------------------------------------ (d) doctor


def test_doctor_reports_shell_and_classifier_rows(tmp_path, no_backend):
    report = run_doctor(_config(True), tmp_path)
    shell_rows = _rows(report, "shell tool")
    assert shell_rows, [row[1] for row in report.rows]
    assert shell_rows[0][0] == "warn"
    assert "allow-unsandboxed-shell" in shell_rows[0][2]
    classifier_rows = _rows(report, "command classifier")
    assert classifier_rows
    assert "static-rule (deny/ask/allow/unknown)" in classifier_rows[0][2]
    assert "fail closed" in classifier_rows[0][2]


def test_doctor_reports_shell_enabled_when_backend_present(tmp_path):
    cfg = _config(True)
    if not sandbox_module.sandbox_status(cfg).active:
        pytest.skip("no bwrap sandbox backend available on this host")
    report = run_doctor(cfg, tmp_path)
    shell_rows = _rows(report, "shell tool")
    assert shell_rows
    assert shell_rows[0][0] == "ok"
    assert "sandboxed via" in shell_rows[0][2]
    backend_rows = _rows(report, "sandbox backend")
    assert backend_rows and backend_rows[0][2]
    classifier_rows = _rows(report, "command classifier")
    assert classifier_rows
    assert "static-rule (deny/ask/allow/unknown)" in classifier_rows[0][2]


def test_doctor_shell_off_reports_unsandboxed_default(tmp_path):
    report = run_doctor(_config(False), tmp_path)
    shell_rows = _rows(report, "shell tool")
    assert shell_rows
    assert "unsandboxed" in shell_rows[0][2]
    assert "sandbox.shell" in shell_rows[0][2]


# ------------------------------------------------------------ defaults


def test_sandbox_off_shell_still_runs_by_default(tmp_path):
    """The fail-closed rule only bites when sandboxing was requested:
    the default (sandbox.shell=false) keeps the documented
    unsandboxed shell, with no warning."""
    policy = resolve_shell_policy(_config(False))
    assert policy.shell_enabled is True
    assert policy.warning is None
    output = _run_tool(_config(False), tmp_path)
    assert not output.is_error
    assert "hi" in output.content


def test_env_optin_values():
    for value in ("1", "true", "yes", "on", "TRUE"):
        import os

        os.environ["DAEMON_ALLOW_UNSANDBOXED"] = value
        try:
            assert resolve_shell_policy(_config(False)).allow_unsandboxed
        finally:
            del os.environ["DAEMON_ALLOW_UNSANDBOXED"]
