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
