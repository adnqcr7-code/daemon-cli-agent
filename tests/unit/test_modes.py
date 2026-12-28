"""Permission modes: default / accept-edits / plan / bypass."""

from pathlib import Path

import pytest

from daemon.permissions import MODES, Effect, PermissionEngine


def _engine(tmp_path, **kw):
    return PermissionEngine(Path(tmp_path), **kw)


def test_default_mode_unchanged(tmp_path):
    engine = _engine(tmp_path)
    assert engine.mode == "default"
    assert engine.check("move_path", {"path": "a", "target": "b"},
                        mutating=True).effect is Effect.ASK
    assert engine.check("write_file", {"path": "x.py"},
                        mutating=True).effect is Effect.ALLOW
    assert engine.check("delete_path", {"path": "x"},
                        mutating=True).effect is Effect.ASK


def test_cycle_order_and_wrap(tmp_path):
    engine = _engine(tmp_path)
    seen = [engine.cycle_mode() for _ in range(4)]
    assert seen == ["accept-edits", "plan", "bypass", "default"]
    assert engine.mode == "default"
    assert MODES == ("default", "accept-edits", "plan", "bypass")


def test_set_mode_validates(tmp_path):
    engine = _engine(tmp_path)
    assert engine.set_mode("plan") == "plan"
    with pytest.raises(ValueError):
        engine.set_mode("yolo")
    assert engine.mode == "plan"  # failed set changes nothing
    with pytest.raises(ValueError):
        _engine(tmp_path, mode="yolo")


def test_accept_edits_auto_approves_edits_only(tmp_path):
    engine = _engine(tmp_path, mode="accept-edits")
    # move_path ASKs by default -> auto-approved
    decision = engine.check("move_path", {"path": "a", "target": "b"},
                            mutating=True)
    assert decision.effect is Effect.ALLOW
    assert any("accept-edits" in r for r in decision.reasons)
    # non-edit ASKs still ask
    assert engine.check("delete_path", {"path": "x"},
                        mutating=True).effect is Effect.ASK
    assert engine.check("web_fetch", {"url": "https://x.dev"},
                        network=True).effect is Effect.ASK
    assert engine.check("mcp_echo_add", {"a": 1},
                        mutating=True).effect is Effect.ASK


def test_accept_edits_still_asks_outside_workspace(tmp_path):
    engine = _engine(tmp_path, mode="accept-edits")
    decision = engine.check("write_file", {"path": "/etc/passwd"},
                            mutating=True)
    assert decision.effect is Effect.ASK


def test_plan_denies_mutating_allows_reads(tmp_path):
    engine = _engine(tmp_path, mode="plan")
    for tool in ("write_file", "edit_file", "delete_path", "git_commit"):
        decision = engine.check(tool, {"path": "x.py"}, mutating=True)
        assert decision.effect is Effect.DENY, tool
        assert any("plan mode" in r for r in decision.reasons), tool
    for tool in ("read_file", "search_files", "git_status", "glob"):
        assert engine.check(tool, {"path": "x.py"},
                            read_only=True).effect is Effect.ALLOW, tool
    # known read tool allowed even without the read_only flag
    assert engine.check("read_file", {"path": "x.py"}).effect is Effect.ALLOW
    # unknown tool, no flags: not read-only -> denied
    assert engine.check("some_new_tool", {}).effect is Effect.DENY


def test_plan_shell_read_only_only(tmp_path):
    engine = _engine(tmp_path, mode="plan")
    assert engine.check("run_command", {"command": "ls -la"},
                        mutating=True).effect is Effect.ALLOW
    assert engine.check("run_command", {"command": "git status"},
                        mutating=True).effect is Effect.ALLOW
    for command in ("npm install", "touch x.txt", "rm -rf /"):
        decision = engine.check("run_command", {"command": command},
                                mutating=True)
        assert decision.effect is Effect.DENY, command


def test_plan_read_tool_ask_still_asks(tmp_path):
    # Read-only but network: normal rules apply (ASK), not blanket allow.
    engine = _engine(tmp_path, mode="plan")
    decision = engine.check("web_search", {"query": "x"},
                            read_only=True, network=True)
    assert decision.effect is Effect.ASK


def test_bypass_auto_approves_asks(tmp_path):
    engine = _engine(tmp_path, mode="bypass")
    for tool, kw in (("delete_path", {"mutating": True}),
                     ("web_fetch", {"network": True}),
                     ("mcp_echo_add", {"mutating": True})):
        decision = engine.check(tool, {"path": "x"}, **kw)
        assert decision.effect is Effect.ALLOW, tool
    decision = engine.check("run_command", {"command": "npm install"},
                            mutating=True)
    assert decision.effect is Effect.ALLOW


def test_floors_survive_every_mode(tmp_path):
    for mode in MODES:
        engine = _engine(tmp_path, mode=mode)
        # credential tool floor
        assert engine.check("read_credentials", {}).effect is Effect.DENY, mode
        # dangerous command floor
        assert engine.check(
            "run_command", {"command": "rm -rf /"},
            mutating=True).effect is Effect.DENY, mode
        assert engine.check(
            "run_command", {"command": "cat ~/.ssh/id_rsa"},
            mutating=True).effect is Effect.DENY, mode


def test_bypass_resolve_and_plan_gate_exempt(tmp_path):
    engine = _engine(tmp_path, mode="bypass")
    decision = engine.check("delete_path", {"path": "x"}, mutating=True)
    assert engine.resolve(decision).effect is Effect.ALLOW
    # bypass never approves plan execution without an approver
    assert engine.approve_plan(plan_id="p1", goal="g", task_count=1,
                               files=[], plan_hash="0" * 64) is False
    assert engine.mode == "bypass"  # restored after the gate


def test_mode_switch_mid_session(tmp_path):
    engine = _engine(tmp_path)
    args = {"path": "a", "target": "b"}
    assert engine.check("move_path", args,
                        mutating=True).effect is Effect.ASK
    engine.set_mode("accept-edits")
    assert engine.check("move_path", args,
                        mutating=True).effect is Effect.ALLOW
    engine.set_mode("plan")
    assert engine.check("move_path", args,
                        mutating=True).effect is Effect.DENY
    engine.set_mode("default")
    assert engine.check("move_path", args,
                        mutating=True).effect is Effect.ASK


def test_steering_reader_never_steals_stdin() -> None:
    """Regression: the steering reader thread blocked on stdin after a
    turn and ate the user's next message, freezing the REPL after the
    first reply. It must not spawn a stdin reader at all."""
    import threading

    from daemon.ui.repl import Repl

    repl = Repl.__new__(Repl)
    before = {t.name for t in threading.enumerate()}
    repl._start_queue_reader()
    repl._stop_queue_reader()
    after = {t.name for t in threading.enumerate()}
    assert "daemon-steering" not in (after - before)
    assert repl._queued == []
