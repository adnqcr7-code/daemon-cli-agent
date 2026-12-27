"""Fork animation engine: stage diffing, priorities, fallbacks."""

import io
import threading
import time

import pytest
from rich.text import Text

from daemon.ui import fork_engine
from daemon.ui.fork_engine import ForkAnimator, ForkStage


class FakeStream(io.StringIO):
    def __init__(self, tty=True):
        super().__init__()
        self._tty = tty

    def isatty(self):
        return self._tty


class FakeConsole:
    def __init__(self, tty=True):
        self.file = FakeStream(tty)
        self.is_terminal = tty
        self.width = 80

    def print(self, *args, **kwargs):
        for arg in args:
            text = arg.plain if hasattr(arg, "plain") else str(arg)
            self.file.write(text + "\n")


@pytest.fixture(autouse=True)
def fake_animations(monkeypatch):
    animations = {
        "idle": [({"eye": "open"}, 60), ({"eye": "blink"}, 60)],
        "thinking": [({"eye": "up"}, 80), ({"eye": "open"}, 80)],
        "success": [({"eye": "happy"}, 120), ({"eye": "open"}, 120)],
        "blink": [({"eye": "blink"}, 50)],
    }
    monkeypatch.setattr(fork_engine, "ANIMATIONS", animations)
    monkeypatch.setattr(fork_engine, "LOOPS", {"thinking"})
    monkeypatch.setattr(fork_engine, "IDLE_VARIANTS", ["idle", "blink"])
    return animations


def make_animator(tty=True, **kwargs):
    console = FakeConsole(tty=tty)
    stage = ForkStage(console, height=10)
    kwargs.setdefault("idle_enabled", False)
    return console, stage, ForkAnimator(stage, **kwargs)


# --------------------------------------------------------------- stage

def test_stage_differential_only_changed_lines():
    console = FakeConsole(tty=True)
    stage = ForkStage(console, height=3)
    stage.draw([Text("aaa"), Text("bbb"), Text("ccc")])
    first = console.file.getvalue()
    assert "aaa" in first and "ccc" in first
    console.file.truncate(0)
    console.file.seek(0)
    stage.draw([Text("aaa"), Text("BBB"), Text("ccc")])
    diff = console.file.getvalue()
    assert "BBB" in diff
    assert "aaa" not in diff and "ccc" not in diff
    assert "\x1b[3A" in diff  # cursor back up over the region


def test_stage_no_change_no_output_and_clear_erases():
    console = FakeConsole(tty=True)
    stage = ForkStage(console, height=2)
    stage.draw([Text("x"), Text("y")])
    console.file.truncate(0)
    console.file.seek(0)
    stage.draw([Text("x"), Text("y")])
    assert console.file.getvalue() == ""
    stage.clear()
    assert "\x1b[2K" in console.file.getvalue()


def test_stage_non_tty_prints_once_static():
    console = FakeConsole(tty=False)
    stage = ForkStage(console, height=3)
    stage.draw([Text("one"), Text("two")])
    stage.draw([Text("changed")])
    out = console.file.getvalue()
    assert "one" in out and "changed" not in out
    assert "\x1b[" not in out


def test_stage_thread_safe_concurrent_draws():
    console = FakeConsole(tty=True)
    stage = ForkStage(console, height=2)
    threads = [threading.Thread(
        target=lambda i=i: [stage.draw([Text(f"t{i}"), Text("x")])
                            for _ in range(20)])
        for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
    assert all(not thread.is_alive() for thread in threads)


# ------------------------------------------------------------ animator

def test_play_and_wait_completes():
    _, _, animator = make_animator()
    try:
        assert animator.play("idle") is True
        assert animator.wait(timeout=3) is True
        assert animator.current is None
    finally:
        animator.stop()


def test_unknown_animation_refused():
    _, _, animator = make_animator()
    try:
        assert animator.play("nope") is False
    finally:
        animator.stop()


def test_priority_lower_refused_during_non_interruptible():
    _, _, animator = make_animator(speed=0.2)  # success takes ~1.2s
    try:
        assert animator.play("success", priority=5) is True
        deadline = time.monotonic() + 2
        while animator.current != "success" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert animator.current == "success"
        assert animator.play("idle", priority=1) is False
        assert animator.play("thinking", priority=9) is True  # interrupts
        deadline = time.monotonic() + 2
        while animator.current != "thinking" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert animator.current == "thinking"
    finally:
        animator.stop()


def test_reduced_motion_single_frame_no_thread():
    console, _, animator = make_animator(reduced_motion=True)
    assert animator.play("success") is True
    assert animator._thread is None
    assert animator.current is None
    assert console.file.getvalue()  # one frame drawn


def test_non_tty_static_final_frame():
    console, _, animator = make_animator(tty=False)
    assert animator.play("idle") is True
    assert animator._thread is None
    out = console.file.getvalue()
    assert out and "\x1b[?25l" not in out  # no cursor tricks


def test_speed_scaling_frame_delay():
    _, _, slow = make_animator(speed=1.0)
    _, _, fast = make_animator(speed=4.0)
    assert slow._frame_delay(400) == pytest.approx(0.4)
    assert fast._frame_delay(400) == pytest.approx(0.1)
    # 24fps cap: tiny durations never go below the frame floor.
    assert fast._frame_delay(1) == pytest.approx(1 / 24)


def test_agents_cap_and_clear():
    console, stage, animator = make_animator()
    stage.height = 12
    animator.set_agents(9, states=["coding"] * 9)
    out = console.file.getvalue()
    assert "+3 more" in out
    animator.clear_agents()
    assert animator._agents == []


def test_stop_joins_thread_and_restores_cursor():
    console, _, animator = make_animator()
    animator.play("thinking", loop=True)
    time.sleep(0.1)
    animator.stop()
    assert animator._thread is None
    assert animator.current is None
    assert "\x1b[?25h" in console.file.getvalue()  # cursor shown again


def test_idle_behaviour_runs_and_interrupts():
    _, _, animator = make_animator(idle_enabled=True)
    try:
        animator.start()
        deadline = time.monotonic() + 3
        seen = None
        while time.monotonic() < deadline:
            if animator.current in ("idle", "blink"):
                seen = animator.current
                break
            time.sleep(0.01)
        assert seen is not None
        assert animator.play("success", priority=5) is True
    finally:
        animator.stop()


def test_benchmark_returns_ms():
    value = fork_engine.benchmark(iterations=20)
    assert isinstance(value, float) and value >= 0


def test_playground_non_tty_prints_frames():
    from daemon.ui.fork_playground import run_preview
    console = FakeConsole(tty=False)
    assert run_preview("idle", console=console) == 0
    out = console.file.getvalue()
    assert "idle" in out and "frames" in out
    assert run_preview("nope", console=console) == 2
    assert run_preview(None, agents=8, console=console) == 0
    assert "+2 more" in console.file.getvalue()
