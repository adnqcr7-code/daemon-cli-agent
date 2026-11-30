"""P0-3: per-run timing attribution + lazy init of unused rails.

- A runtime run (demo provider, trivial task) emits a timing dict with
  all six keys, measured with perf_counter, parts disjoint and within
  total_s.
- A read-only trivial task creates no checkpoint/worktree artefacts:
  checkpoints, worktrees and subagents are already lazy — they are
  instantiated only when a mutating action / worktree flag / subagent
  dispatch actually occurs. These tests pin that.
- The reflex engine (the one file read AgentRuntime.__init__ used to
  do unconditionally) is built lazily, on first use inside run().
- The evaluation pickup maps a run payload's timing dict into the
  report; absent timing stays null.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from daemon.agent.reflex import ReflexEngine
from daemon.agent.runtime import AgentRuntime
from daemon.agent.session import Session, SessionMeta
from daemon.checkpoints import CheckpointManager
from daemon.cli import main
from daemon.context import build_context
from daemon.evaluation import _timing
from daemon.memory import MemoryStore
from daemon.permissions import PermissionEngine
from daemon.project import ProjectIndex
from daemon.providers.demo import DEMO_MODEL_ID, DemoAdapter
from daemon.providers.registry import AdapterRegistry
from daemon.tools import default_registry

_KEYS = {"setup_s", "provider_s", "tool_s",
         "verification_s", "checkpoint_s", "total_s"}
SOURCE = "def add(a, b):\n    return a + b\n"


def _adapter() -> DemoAdapter:
    adapter = AdapterRegistry().create_by_id("demo")
    assert isinstance(adapter, DemoAdapter)
    return adapter


def _runtime(workspace, *, checkpoints=None):
    adapter = _adapter()
    model = asyncio.run(adapter.list_models())[0]
    session = Session(meta=SessionMeta(workspace=str(workspace),
                                       provider="demo", model=DEMO_MODEL_ID))
    index = ProjectIndex(workspace)
    index.build()
    runtime = AgentRuntime(
        adapter=adapter, model=model, registry=default_registry(),
        permissions=PermissionEngine(workspace, assume_yes=True),
        session=session, workspace=workspace,
        memory=MemoryStore(workspace),
        checkpoints=(CheckpointManager(workspace) if checkpoints is None
                     else checkpoints),
        index=index)
    return runtime, adapter


def _assert_timing_shape(timing, *, total_floor: float = 0.0):
    assert timing is not None
    assert set(timing) == _KEYS
    for key, value in timing.items():
        assert isinstance(value, float), key
        assert value >= 0.0, key
    parts = sum(timing[key] for key in _KEYS - {"total_s"})
    # Parts are disjoint by construction; rounding to ms may push the
    # sum a few ms over total_s, hence the tolerance.
    assert timing["total_s"] + 0.01 >= parts
    assert timing["total_s"] >= total_floor


# ------------------------------------------------------------ (a) timing shape

def test_trivial_run_emits_full_timing_dict(workspace):
    runtime, adapter = _runtime(workspace)
    try:
        result = asyncio.run(runtime.run("Say hello"))
    finally:
        asyncio.run(adapter.close())
    assert result.timing is not None
    _assert_timing_shape(result.timing)
    # total_s spans the same window as duration_s here (no
    # context-build timestamp was supplied); 1ms tolerance covers
    # the timing dict's ms rounding vs duration_s's raw float.
    assert result.timing["total_s"] >= result.duration_s - 0.001
    # Nothing changed, nothing executed: no verification, no checkpoint.
    assert result.timing["verification_s"] == 0.0
    assert result.timing["checkpoint_s"] == 0.0
    assert result.tool_calls == 0


def test_mutating_run_attributes_tool_checkpoint_verification(workspace):
    (workspace / "a.py").write_text(SOURCE, encoding="utf-8")
    runtime, adapter = _runtime(workspace)
    try:
        result = asyncio.run(runtime.run("add a docstring to a.py"))
    finally:
        asyncio.run(adapter.close())
    _assert_timing_shape(result.timing)
    assert result.files_changed == ["a.py"]
    assert result.tool_calls == 2
    # The edit went through the checkpoint path, and the unrounded
    # accumulator proves create() was actually timed (the rounded
    # checkpoint_s may legitimately be 0.0 on a tiny file).
    assert runtime._checkpoint_elapsed() > 0.0
    assert runtime.checkpoints.latest() is not None
    # Verification ran because files changed.
    assert result.verification, "verification must run when files changed"
    assert result.timing["verification_s"] >= 0.0


def test_cli_run_json_carries_timing(home, workspace):
    (workspace / "a.py").write_text(SOURCE, encoding="utf-8")
    result = CliRunner().invoke(main, [
        "run", "Say hello", "--provider", "demo", "--workspace",
        str(workspace), "--yes", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    _assert_timing_shape(payload["timing"])
    # setup_s covers the context build (index/repomap) before the
    # first provider call, so it is real, measured time — not zero.
    assert payload["timing"]["setup_s"] > 0.0


# ------------------------------------------------------- (b) lazy / no artefacts

def test_read_only_run_creates_no_checkpoint_or_worktree(workspace):
    runtime, adapter = _runtime(workspace)
    try:
        result = asyncio.run(runtime.run("Say hello"))
    finally:
        asyncio.run(adapter.close())
    assert result.files_changed == []
    daemon_dir = workspace / ".daemon"
    # No checkpoint scaffolding: CheckpointManager.__init__ creates
    # nothing on disk and create() only runs inside mutating tools.
    assert not (daemon_dir / "checkpoints").exists()
    # No worktree: worktrees are created only behind --worktree, never
    # by the runtime.
    assert not (daemon_dir / "worktrees").exists()
    assert not (daemon_dir / "worktrees.json").exists()


def test_checkpoint_manager_constructs_without_disk_io(tmp_path):
    manager = CheckpointManager(tmp_path / "ws")
    assert not manager.root.exists()
    assert manager.list() == []


def test_reflex_engine_is_built_lazily_on_first_use(workspace):
    built: list[ReflexEngine] = []

    class CountingEngine(ReflexEngine):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            built.append(self)

    import daemon.agent.runtime as runtime_module

    runtime, adapter = _runtime(workspace)
    try:
        # Construction alone must not build the engine (its store read
        # of .daemon/reflex.json used to happen in __init__).
        assert runtime._reflex_engine is None
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(runtime_module, "ReflexEngine", CountingEngine)
        try:
            assert len(built) == 0
            result = asyncio.run(runtime.run("Say hello"))
        finally:
            monkeypatch.undo()
        assert result.timing is not None
        assert len(built) == 1
        assert runtime._reflex_engine is built[0]
    finally:
        asyncio.run(adapter.close())


def test_build_context_records_setup_start(home, workspace):
    ctx = build_context(workspace=workspace, interactive=False,
                        profile_id="demo")
    try:
        assert ctx.setup_started_at is not None
        assert ctx.setup_started_at > 0
    finally:
        ctx.close()


# --------------------------------------------------- (c) evaluation pickup

def test_timing_pickup_maps_payload_phases():
    payload = {"timing": {
        "setup_s": 0.5, "provider_s": 1.25, "tool_s": 0.75,
        "checkpoint_s": 0.05}}
    timing = _timing(payload, verification_s=0.2, elapsed=3.0)
    assert timing == {
        "setup_s": 0.5, "provider_s": 1.25, "tool_s": 0.75,
        "verification_s": 0.2, "checkpoint_s": 0.05, "total_s": 3.0}


def test_timing_pickup_keeps_nulls_when_payload_has_no_timing():
    timing = _timing({}, verification_s=0.2, elapsed=3.0)
    assert timing == {
        "setup_s": None, "provider_s": None, "tool_s": None,
        "verification_s": 0.2, "checkpoint_s": None, "total_s": 3.0}


def test_timing_pickup_ignores_non_numeric_values():
    timing = _timing({"timing": {"setup_s": "fast", "provider_s": None}},
                     verification_s=0.1, elapsed=1.0)
    assert timing["setup_s"] is None
    assert timing["provider_s"] is None


def test_eval_demo_report_timing_is_fully_populated(home):
    from daemon.evaluation import run_evaluations

    task_file = (Path(__file__).resolve().parents[2] / "daemon" / "evals" / "demo_tasks.json")
    report = run_evaluations((f"demo={DEMO_MODEL_ID}",), task_file=task_file)
    run = report["runs"][0]
    assert run["passed"] is True
    timing = run["timing"]
    assert set(timing) == _KEYS
    for key in ("setup_s", "provider_s", "tool_s", "checkpoint_s"):
        assert isinstance(timing[key], float), key
    assert timing["total_s"] == run["elapsed_s"]
