"""One-shot and diagnostic contracts, with no remote calls."""

import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from daemon.cli import main
from daemon.config import Config
from daemon.doctor import Report, _check_mcp, _check_network
from daemon.errors import ProviderError


def test_answer_only_matches_structured_output(home, workspace):
    runner = CliRunner()
    args = ["run", "--provider", "demo", "-w", str(workspace), "-"]
    result = runner.invoke(main, [*args, "--answer-only"], input="hello\n")
    structured = runner.invoke(main, [*args, "--json"], input="hello\n")
    assert result.exit_code == structured.exit_code == 0
    assert "SCRIPTED" in result.stderr
    assert result.stdout.strip() == json.loads(structured.stdout)["text"].strip()
    assert runner.invoke(main, args, input=" ").exit_code == 2


def test_bad_config_has_clean_error_at_installed_entry_point(home, workspace):
    (home / "config.toml").write_text("broken = [")
    runner = CliRunner()
    for args in [["doctor"], ["run", "hello", "--json"]]:
        result = runner.invoke(main, [*args, "-w", str(workspace)])
        assert result.exit_code == 2
        assert "daemon config path" in result.output
        assert "Traceback" not in result.output
    assert not json.loads(result.stdout)["ok"]


def test_no_profile_guides_to_setup(home, workspace):
    result = CliRunner().invoke(main, ["run", "-w", str(workspace), "hello", "--json"])
    assert result.exit_code == 3
    assert "daemon auth add" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize(("status", "reason", "command"), [
    (401, "response body", "daemon auth test"),
    (429, "too many requests", "daemon models list"),
    (None, "timeout", "daemon doctor --net"),
    (None, "connection refused", "daemon doctor --net"),
])
def test_provider_errors_have_commands(status, reason, command):
    exc = ProviderError(reason, status=status, retryable=status is None)
    assert command in exc.hint
    if status == 401:
        assert reason not in str(exc)


def test_trust_is_not_connectivity():
    report = Report()
    _check_mcp(report, {"mcp.servers": {"local": {"trusted": True}}})
    assert report.rows[0][0] == "info"
    assert "not connected" in report.rows[0][2]


@pytest.mark.parametrize("status", [401, 429, 500])
def test_provider_rejections_never_green(home, monkeypatch, status):
    from daemon.auth.manager import AuthManager
    from daemon.auth.store import Profile

    async def verify():
        raise ProviderError("provider body", status=status)

    async def close():
        closed.append(True)

    closed = []
    auth = AuthManager()
    adapter = SimpleNamespace(verify=verify, close=close)
    monkeypatch.setattr(auth.registry, "create", lambda *a, **kw: adapter)
    monkeypatch.setattr(auth.store, "active", lambda: Profile(provider="ollama"))
    monkeypatch.setattr("daemon.auth.manager.AuthManager", lambda config: auth)
    report = Report()
    _check_network(report, Config.load())
    assert report.failures == 1 and closed
    assert "provider body" not in str(report.rows)
