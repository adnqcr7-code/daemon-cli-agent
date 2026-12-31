"""A grant belongs to one session and one reviewed operation."""

import pytest

from daemon.config import Config, project_dir
from daemon.errors import SandboxError
from daemon.permissions import Effect, PermissionEngine
from daemon.sandbox import plan_for, resolve_shell_policy


def test_grant_expires_on_session_switch(tmp_path):
    engine = PermissionEngine(tmp_path, run_id="first", approver=lambda _: (True, True))
    args = {"command": "pip install requests --quiet"}
    assert engine.resolve(engine.check("run_command", args)).approved
    engine.run_id = "first"
    assert engine.check("run_command", args).approved
    changed = {"command": "pip install requests --upgrade"}
    assert engine.check("run_command", changed).effect is Effect.ASK
    engine.run_id = "second"
    assert engine.check("run_command", args).effect is Effect.ASK


def test_accept_edits_cannot_override_outside_denial(tmp_path):
    engine = PermissionEngine(tmp_path, mode="accept-edits", approver=lambda _: (False, True))
    args = {"path": "../other"}
    assert engine.resolve(engine.check("write_file", args)).effect is Effect.DENY
    assert not engine.session_overrides


def test_checkout_cannot_disable_default_sandbox(home, tmp_path, monkeypatch):
    monkeypatch.delenv("DAEMON_ALLOW_UNSANDBOXED", raising=False)
    monkeypatch.setattr("daemon.sandbox._bwrap_path", lambda: None)
    project_dir(tmp_path).mkdir(exist_ok=True)
    (project_dir(tmp_path) / "config.toml").write_text("[sandbox]\nshell=false\n")
    config = Config.load(tmp_path)
    assert config.get("sandbox.shell") is True
    config.shell_policy = resolve_shell_policy(config)
    assert not config.shell_policy.shell_enabled
    with pytest.raises(SandboxError, match="Refusing"):
        plan_for(config, tmp_path)


def test_new_mutators_and_background_jobs_require_review(tmp_path):
    engine = PermissionEngine(tmp_path)
    assert engine.check("unknown_writer", {}, mutating=True).effect is Effect.ASK
    job = engine.check("bash_background", {"command": "npm test"}, mutating=True)
    assert job.effect is Effect.ASK
    assert "npm test" in job.summary
    assert not engine.resolve(job).approved


def test_shell_startup_probes_only_actual_execution_backend(monkeypatch):
    from daemon import sandbox, sandbox_backends

    def unexpected(*args, **kwargs):
        raise AssertionError("shell startup probed an unrelated container daemon")

    monkeypatch.setattr(sandbox_backends, "select_backend", unexpected)
    monkeypatch.setattr(sandbox, "sandbox_status", lambda config: sandbox.SandboxStatus(
        enabled=True, level="full", reason="live wrap succeeded"))
    policy = sandbox.resolve_shell_policy(Config.load())
    assert policy.backend_available and policy.backend_name == "bwrap"
