"""Fork animation playground: ``daemon mascot --preview`` backend.

Plays studio Fork animations (22, human-feel pass) with name labels.
TTY: differential stage playback. Pipe: labelled frame blocks.
"""

from __future__ import annotations

import time
from typing import Optional

from rich.console import Console
from rich.text import Text

from .fork_studio import (STATE_MAP, studio_fps, studio_frame_count,
                          studio_lines, studio_names)


def run_preview(name: Optional[str] = None, speed: float = 1.0,
                agents: int = 0, console: Optional[Console] = None) -> int:
    """Preview Fork animations. Returns a process-style exit code."""
    console = console or Console()
    available = studio_names()
    if name is not None:
        key = STATE_MAP.get(name, name)
        if key not in available:
            console.print(Text(
                f"unknown animation {name!r}; available: "
                + ", ".join(available), style="red"))
            return 2
        names = [key]
    else:
        names = available
    if agents:
        names = ["splitting", "merging"]
        console.print(Text(f"sub-agents ×{agents}", style="bold #a78bfa"))
        if agents > 6:
            console.print(Text(f"  +{agents - 6} more", style="grey58"))

    from .fork_engine import ForkStage
    probe = ForkStage(console, height=1)
    try:
        for anim in names:
            count = studio_frame_count(anim)
            fps = studio_fps(anim)
            console.print(Text(f"── {anim} ({count} frames @{fps}fps) ──",
                               style="bold #a78bfa"))
            if not probe.is_tty:
                for index in range(count):
                    console.print(Text(f"[{anim} #{index}]",
                                       style="grey58"))
                    for line in studio_lines(anim, index):
                        console.print(line)
                continue
            stage = ForkStage(console, height=len(studio_lines(anim, 0)))
            stage.hide_cursor()
            try:
                for index in range(count):
                    stage.draw(studio_lines(anim, index))
                    time.sleep(1.0 / (fps * max(speed, 0.1)))
            finally:
                stage.clear()
                stage.show_cursor()
    except KeyboardInterrupt:
        return 130
    return 0
