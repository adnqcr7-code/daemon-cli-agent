"""Option (b) repomap refresh: files changed mid-run are reported to the
model as a short note on the next request, not by rebuilding the system
prompt (whose cached prefix must stay byte-identical).

- A file created mid-run appears in the next request's note (as "new").
- A file edited mid-run appears as "changed"; a deleted one as "removed".
- No file change means no note.
- The system prompt is byte-identical before and after the refresh.
- The note is capped (10 files, then "+N more") and sent once.
- Delete/move tool calls (which carry no "path" metadata) are tracked
  from their call arguments.
"""

from __future__ import annotations

import asyncio

from daemon.agent.runtime import AgentRuntime, RunResult
from daemon.agent.session import Session, SessionMeta
from daemon.checkpoints import CheckpointManager
from daemon.memory import MemoryStore
from daemon.permissions import PermissionEngine
from daemon.project import ProjectIndex
from daemon.providers.demo import DEMO_MODEL_ID
from daemon.providers.registry import AdapterRegistry
from daemon.providers.types import StreamEvent, ToolCall, Usage
from daemon.tools import ToolOutput, default_registry

SOURCE = "def add(a, b):\n    return a + b\n"
_NOTE_PREFIX = "Repo map update"


def _scripted_adapter(script):
    """Demo adapter (built by the registry, so it has its descriptor)
    with a scripted reply sequence, recording requests.

    Each entry of ``script`` is (text, tool_calls) for one chat call;
    the last entry repeats.
    """
    adapter = AdapterRegistry().create_by_id("demo")
    requests: list = []

    async def chat(request):
        requests.append(request)
        index = min(len(requests) - 1, len(script) - 1)
        text, calls = script[index]
        if text:
            yield StreamEvent(kind="text", text=text)
        if calls:
            yield StreamEvent(kind="tool_calls", tool_calls=calls)
        yield StreamEvent(kind="usage", usage=Usage())
        yield StreamEvent(kind="done",
                          finish_reason="tool_calls" if calls else "stop")

    adapter.chat = chat  # type: ignore[method-assign]
    adapter.requests = requests  # type: ignore[attr-defined]
    return adapter


def _runtime(workspace, *, adapter=None):
    adapter = adapter or AdapterRegistry().create_by_id("demo")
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
        checkpoints=CheckpointManager(workspace),
        index=index)
    return runtime, adapter


def _notes(request):
    """Repo-map refresh notes among a request's messages."""
    return [m.text for m in request.messages
            if m.text and m.text.startswith(_NOTE_PREFIX)]


def test_new_file_created_mid_run_appears_in_next_note(tmp_path) -> None:
    adapter = _scripted_adapter([
        (None, [ToolCall(id="c1", name="write_file", arguments={
            "path": "brand_new.py", "content": "x = 1\n"})]),
        ("done", []),
    ])
    runtime, _ = _runtime(tmp_path, adapter=adapter)
    result = asyncio.run(runtime.run("create brand_new.py"))
    assert (tmp_path / "brand_new.py").exists()
    assert len(adapter.requests) == 2
    assert _notes(adapter.requests[0]) == []
    assert len(_notes(adapter.requests[1])) == 1
    assert "new: brand_new.py" in _notes(adapter.requests[1])[0]
    # The note is request-copy only: never in the session transcript.
    assert not any(_NOTE_PREFIX in (m.text or "")
                   for m in runtime.session.messages)
    # The run appends a "[daemon verification] ..." footer to the text.
    assert result.text.startswith("done")


def test_no_file_change_means_no_note(tmp_path) -> None:
    adapter = _scripted_adapter([("nothing to do", [])])
    runtime, _ = _runtime(tmp_path, adapter=adapter)
    asyncio.run(runtime.run("just say hi"))
    assert len(adapter.requests) == 1
    assert _notes(adapter.requests[0]) == []


def test_system_prompt_unchanged_after_refresh(tmp_path) -> None:
    """End-to-end with the real demo provider: it edits a.py mid-run.

    The edit is reported as "changed: a.py" on the next request, and
    every request carries the byte-identical frozen system prompt.
    """
    (tmp_path / "a.py").write_text(SOURCE)
    runtime, adapter = _runtime(tmp_path)
    seen = []
    original_chat = adapter.chat

    async def recording(request):
        seen.append(request)
        async for event in original_chat(request):
            yield event

    adapter.chat = recording  # type: ignore[method-assign]
    asyncio.run(runtime.run("add a docstring to a.py"))
    assert len(seen) >= 3
    systems = {request.system for request in seen}
    assert len(systems) == 1
    assert systems.pop() == runtime._run_system_prompt
    assert _notes(seen[0]) == []
    noted = [note for request in seen[1:] for note in _notes(request)]
    assert len(noted) == 1
    assert "changed: a.py" in noted[0]
    assert '"""' in (tmp_path / "a.py").read_text()


def test_note_is_capped_and_sent_once(tmp_path) -> None:
    (tmp_path / "a.py").write_text(SOURCE)
    runtime, _ = _runtime(tmp_path)
    runtime._current_task = "bulk change"
    runtime._run_system_prompt = runtime.system_prompt()
    runtime._prefix_guard.reset("test")
    runtime._active_result = RunResult()
    runtime.session.add_user("bulk change")
    runtime._repomap_block()
    changed = {f"new_{i:02d}.py" for i in range(12)}
    for name in changed:
        (tmp_path / name).write_text("x = 1\n")
    runtime._repomap_changed_files = set(changed)
    first = runtime._build_request()
    notes = _notes(first)
    assert len(notes) == 1
    assert notes[0].count(".py") == 10
    assert "(+2 more)" in notes[0]
    # Sent once: the next request carries no note.
    second = runtime._build_request()
    assert _notes(second) == []


def test_deleted_file_reported_as_removed(tmp_path) -> None:
    (tmp_path / "old.py").write_text(SOURCE)
    runtime, _ = _runtime(tmp_path)
    runtime._current_task = "remove old.py"
    runtime._run_system_prompt = runtime.system_prompt()
    runtime._prefix_guard.reset("test")
    runtime._active_result = RunResult()
    runtime.session.add_user("remove old.py")
    runtime._repomap_block()
    (tmp_path / "old.py").unlink()
    runtime._repomap_changed_files = {"old.py"}
    request = runtime._build_request()
    notes = _notes(request)
    assert len(notes) == 1
    assert "removed: old.py" in notes[0]


def test_delete_and_move_tracked_from_call_arguments(tmp_path) -> None:
    runtime, _ = _runtime(tmp_path)
    delete_call = ToolCall(id="d1", name="delete_path",
                           arguments={"path": "gone.py"})
    move_call = ToolCall(id="m1", name="move_path",
                         arguments={"path": "src.py", "target": "dst.py"})
    output = ToolOutput(content="ok", metadata={})
    assert runtime._repomap_changed_paths(delete_call, output) == ["gone.py"]
    assert runtime._repomap_changed_paths(move_call, output) == [
        "src.py", "dst.py"]
    # Metadata wins for tools that carry it, with no duplicates.
    write_call = ToolCall(id="w1", name="write_file",
                          arguments={"path": "a.py", "content": "x"})
    meta_output = ToolOutput(content="ok", metadata={"path": "a.py"})
    assert runtime._repomap_changed_paths(write_call, meta_output) == ["a.py"]


def test_no_note_without_a_repomap_block(tmp_path) -> None:
    """A runtime with no index (and therefore no map block) reports
    nothing — there is no stale map to refresh."""
    adapter = AdapterRegistry().create_by_id("demo")
    model = asyncio.run(adapter.list_models())[0]
    session = Session(meta=SessionMeta(workspace=str(tmp_path),
                                       provider="demo", model=DEMO_MODEL_ID))
    runtime = AgentRuntime(
        adapter=adapter, model=model, registry=default_registry(),
        permissions=PermissionEngine(tmp_path, assume_yes=True),
        session=session, workspace=tmp_path,
        memory=MemoryStore(tmp_path),
        checkpoints=CheckpointManager(tmp_path), index=None)
    runtime._current_task = "bulk change"
    runtime._run_system_prompt = runtime.system_prompt()
    runtime._active_result = RunResult()
    runtime.session.add_user("bulk change")
    runtime._repomap_changed_files = {"a.py"}
    request = runtime._build_request()
    assert _notes(request) == []
