"""REPL regressions with a real loop, terminal discipline and subprocess."""
import asyncio
import io
import os
import sys

import pytest

from daemon.context import build_context
from daemon.tools.shell import run_shell
from daemon.ui.render import Renderer
from daemon.ui.repl import Repl, _interrupt_keys
from daemon.ui.themes import OBSIDIAN


def test_ten_turns_one_repl(home, workspace, monkeypatch):
    lines = [f"Explain a hash map number {i}" for i in range(10)]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines + ["/exit", ""])))
    output = io.StringIO()
    renderer = Renderer(OBSIDIAN, stream=output, plain=True)
    ctx = build_context(workspace=workspace, renderer=renderer, profile_id="demo")
    Repl(ctx, renderer).start()
    assert [m.text for m in ctx.session.messages if m.role == "user"] == lines
    assert len([m for m in ctx.session.messages if m.role == "assistant"]) == 10
    assert "\x1b" not in output.getvalue()


def test_delta_preserves_lines_and_spacing_on_resize():
    output = io.StringIO()
    renderer = Renderer(OBSIDIAN, stream=output)
    chunks = ["firstline with spaces", "   ", "\n\n", "  longword123456789", "\nlast"]

    async def send():
        for width, chunk in enumerate(chunks, 3):
            renderer.console.width = width
            await renderer.text_delta(chunk)
        await renderer.text_done()

    asyncio.run(send())
    assert output.getvalue() == "".join(chunks) + "\n"


@pytest.mark.parametrize("key", [b"\x03", b"\x1b"])
@pytest.mark.parametrize("tool", [True, False])
def test_interrupt_restores_terminal_and_reaps_child(key, tool, tmp_path, monkeypatch):
    import termios

    master, slave = os.openpty()
    before = termios.tcgetattr(slave)
    output = []

    async def receive(line):
        output.append(line)
        os.write(master, key)

    async def stream():
        await receive("partial")
        await asyncio.sleep(10)

    async def run():
        loop = asyncio.get_running_loop()
        task = loop.create_task(run_shell("echo $$; exec sleep 10", cwd=tmp_path,
                                          on_line=receive) if tool else stream())
        with _interrupt_keys(loop, task), pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        assert termios.tcgetattr(slave) == before
        if tool:
            with pytest.raises(ProcessLookupError):
                os.kill(int(output[0]), 0)
        else:
            assert output == ["partial"]
        os.write(master, b"next\n")
        assert os.read(slave, 5) == b"next\n"

    try:
        with os.fdopen(slave) as stdin:
            monkeypatch.setattr(sys, "stdin", stdin)
            asyncio.run(run())
    finally:
        os.close(master)


def test_long_shell_line_drains(tmp_path):
    code, output, timeout = asyncio.run(run_shell(
        "printf '%090000d' 0", cwd=tmp_path, timeout_s=2))
    assert (code, output, timeout) == (0, "0" * 90000, False)
