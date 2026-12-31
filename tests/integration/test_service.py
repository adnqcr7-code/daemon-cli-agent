import asyncio

from daemon.service import SessionService


def test_service_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("DAEMON_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    target = root / "a.py"
    original = "def add(a, b):\n    return a + b\n"
    target.write_text(original)
    events = []
    allow = False

    def receive(event):
        events.append(event.kind)
        if event.kind == "permission-request":
            service.answer(event.key, allow)

    service = SessionService.open(root, receive, profile_id="demo")
    sid = service.context.session.meta.id

    async def run():
        nonlocal allow
        await service.send("add a docstring to a.py")
        assert target.read_text() == original
        assert "permission-request" in events
        allow = True
        await service.send("add a docstring to a.py")
        assert target.read_text() != original
        assert {"diff", "tool-start", "tool-end", "checkpoint", "done"} <= set(events)
        await service.undo(service.checkpoint_id)
        assert target.read_text() == original
        for i in range(10):
            result = await service.send(f"hello {i}")
            assert result.tool_calls == 0
        await service.context.adapter.close()

    try:
        asyncio.run(run())
    finally:
        service.context.close()
    resumed = SessionService.open(root, receive, session_id=sid)
    assert resumed.context.session.last_user_text() == "hello 9"
    resumed.context.close()


def test_read_only_reviewer_lifecycle(tmp_path):
    events = []
    service = SessionService.open(tmp_path, events.append, profile_id="demo")
    try:
        result = asyncio.run(service.review("Review the file structure"))
        assert result.ok
        assert events[0].kind == "agent-start"
        assert events[-1].kind == "agent-end"
        assert not events[-1].failed
        assert not service.reviewing
    finally:
        service.context.close()


def test_child_task_streams_associate_with_their_call(tmp_path):
    from daemon.tools import ToolOutput

    events = []
    service = SessionService.open(tmp_path, events.append, profile_id="demo")

    async def call(label):
        await service.tool_start("search_files", label)
        await asyncio.wait_for(service.tool_line("search_files", label), 1)
        await service.tool_end("search_files", ToolOutput(content=label))

    async def go():
        await asyncio.gather(call("one"), call("two"))

    try:
        asyncio.run(go())
        assert len({event.key for event in events}) == 2
        for label in ("one", "two"):
            assert len({e.key for e in events if e.text == label}) == 1
    finally:
        service.context.close()
