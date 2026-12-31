"""Simple CLI motion: spinner, shimmer, arrow-key chooser.

Claude Code style — small, clean, one line. Fork the mascot is
saved in fork_studio.py / the playground, not used in the CLI.

Flicker rules (how Claude Code / Ink avoid the "keeps updating"
blink, applied to our one-line frames):

* One frame = one write. The whole frame is built in memory first,
  then written in a single ``write()`` — never clear-then-print in
  separate writes, which lets the terminal paint the blank line
  in between.
* Every frame is wrapped in DEC private mode 2026 synchronized
  output (BSU/ESU): supporting terminals buffer the frame and
  paint it atomically; others just ignore the markers.
* Overwrite in place: ``\\r`` + new text + clear-to-EOL *after*
  the text, so leftovers vanish without a blank flash first.
* The cursor is hidden while animating (no cursor jumping back
  and forth across the line every frame) and restored on stop.
* Identical frames are not rewritten (frame diffing, lite), the
  line is cropped to the terminal width so it can never wrap
  into ghost lines, and the shimmer is gentle — the glyph moves,
  the word mostly sits still.
"""

from __future__ import annotations

import math
import os
import sys
import threading
import time

from rich.text import Text

SPINNER = ("✻", "✽", "✶", "✳", "✢", "✣")
VERBS = ("Conjuring", "Poking the bugs", "Untangling", "Brewing",
         "Summoning", "Whispering to the machine", "Stirring the pot",
         "Reading the runes")
VIOLET = (167, 139, 250)

# DEC 2026 synchronized output + cursor visibility.
BSU = "\x1b[?2026h"   # begin synchronized update
ESU = "\x1b[?2026l"   # end synchronized update (paint now)
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
CLEAR_EOL = "\x1b[K"

FRAME_SECONDS = 0.12   # glyph cycle, ~8fps like Claude Code's spinner
VERB_SECONDS = 4.0     # verb changes rarely, not every couple seconds


def motion_enabled() -> bool:
    return not (os.environ.get("DAEMON_NO_ANIM")
                or os.environ.get("DAEMON_REDUCED_MOTION"))


def render_ansi(console, text: Text) -> str:
    """Render a Rich Text to an ANSI string without writing it."""
    with console.capture() as capture:
        console.print(text, end="", markup=False, highlight=False)
    return capture.get()


def write_frame(stream, body: str) -> None:
    """Write one animation frame atomically: BSU + body + ESU,
    in a single write() so the terminal never paints a half-frame."""
    stream.write(BSU + body + ESU)
    stream.flush()


def _cropped(console, line: Text) -> Text:
    """Crop to terminal width - 1: a wrapped spinner line leaves
    ghost rows behind that \\r can never reach back to clear."""
    # Rich reports 80 on TERM=dumb even with an explicit narrow width.
    width = getattr(console, "_width", None) or getattr(console, "width", None) or 80
    line = line.copy()
    line.truncate(max(0, width - 1), overflow="ellipsis")
    return line


def shimmer(text: str, tick: float) -> Text:
    """Violet text with a slow, gentle light wave through it.

    Low contrast on purpose: a strong fast shimmer makes the whole
    word flash every frame, which reads as flicker."""
    out = Text()
    for index, char in enumerate(text):
        level = 0.80 + 0.20 * math.sin(tick * 2.2 - index * 0.35)
        red, green, blue = (min(255, int(channel * level + 25))
                            for channel in VIOLET)
        out.append(char, style=f"bold #{red:02x}{green:02x}{blue:02x}")
    return out


class Spinner:
    """One-line spinner: ✻ Verb… (12s · esc to interrupt)."""

    def __init__(self, console, label: str | None = None,
                 stream=None) -> None:
        self.console = console
        self.label = label  # fixed label (tool name) or None = verbs
        self.stream = stream if stream is not None else sys.stdout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._started = 0.0
        self._last_frame: str | None = None
        self._cursor_hidden = False

    def start(self) -> None:
        if not motion_enabled() or not self.stream.isatty():
            return
        self._started = time.monotonic()
        self._thread = threading.Thread(target=self._spin,
                                        name="daemon-spinner",
                                        daemon=True)
        self._thread.start()

    def _frame(self, frame: int, elapsed: float) -> str:
        if self.label:
            verb = self.label
        else:
            verb = VERBS[int(elapsed // VERB_SECONDS) % len(VERBS)]
        line = Text("  ")
        line.append(SPINNER[frame % len(SPINNER)] + " ",
                    style="bold #a78bfa")
        line.append_text(shimmer(verb + "…", elapsed))
        line.append(f"  ({int(elapsed)}s · esc to interrupt)",
                    style="grey58")
        return render_ansi(self.console, _cropped(self.console, line))

    def _draw(self, frame: int, elapsed: float) -> None:
        body = "\r" + self._frame(frame, elapsed) + CLEAR_EOL
        if body == self._last_frame:
            return  # frame diff: nothing changed, write nothing
        self._last_frame = body
        if not self._cursor_hidden:
            body = HIDE_CURSOR + body
            self._cursor_hidden = True
        write_frame(self.stream, body)

    def _spin(self) -> None:
        frame = 0
        # Draw immediately, then tick — no blank gap at the start.
        while not self._stop.is_set():
            self._draw(frame, time.monotonic() - self._started)
            frame += 1
            if self._stop.wait(FRAME_SECONDS):
                break

    def stop(self) -> float:
        elapsed = time.monotonic() - self._started if self._started else 0
        if self._thread is not None:
            self._stop.set()
            self._thread.join(timeout=1)
            self._thread = None
            if self.stream.isatty():
                # Clear the line and give the cursor back, atomically.
                write_frame(self.stream,
                            "\r" + CLEAR_EOL + SHOW_CURSOR)
                self._cursor_hidden = False
                self._last_frame = None
        return elapsed


def arrow_choose(console, options: list[str],
                 default: int = 0) -> int | None:
    """←/→ (or h/l/tab) move, Enter picks, Esc cancels.

    Returns the chosen index, or None on cancel. Falls back to a
    typed prompt when stdin is not a TTY.
    """
    if not sys.stdin.isatty():
        return None
    try:
        import select
        import termios
        import tty
    except ImportError:  # pragma: no cover - non-POSIX
        return None
    static = not motion_enabled() or not sys.stdout.isatty()
    selected = default
    last_frame: str | None = None

    def draw() -> None:
        nonlocal last_frame
        if static:
            print("Selected " + options[selected] + " (arrows to move, Enter to confirm, Esc to deny)",
                  end="\r\n", flush=True)
            return
        line = Text("  ")
        for index, option in enumerate(options):
            if index == selected:
                line.append(f" ❯ {option} ",
                            style="bold white on #6d28d9")
            else:
                line.append(f"   {option} ", style="grey62")
            line.append(" ")
        line.append("  ←→ move · enter pick", style="grey42")
        body = "\r" + render_ansi(console, _cropped(console, line)) \
            + CLEAR_EOL
        if body == last_frame:
            return
        last_frame = body
        write_frame(sys.stdout, body)

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        if not static:
            write_frame(sys.stdout, HIDE_CURSOR)
        draw()
        while True:
            char = os.read(fd, 1).decode("ascii", errors="replace")
            if not char:
                return None
            if char in ("\r", "\n"):
                return selected
            if char in ("\x1b", "\x03"):  # esc / ctrl-c
                # arrow keys arrive as ESC [ C/D
                if char == "\x1b":
                    if not select.select([fd], [], [], 0.08)[0]:
                        return None
                    if os.read(fd, 1) == b"[" and select.select([fd], [], [], 0.08)[0]:
                        direction = os.read(fd, 1).decode("ascii", errors="replace")
                        if direction == "C":
                            selected = (selected + 1) % len(options)
                        elif direction == "D":
                            selected = (selected - 1) % len(options)
                        else:
                            return None
                        draw()
                        continue
                return None
            if char in ("l", "\t"):
                selected = (selected + 1) % len(options)
            elif char == "h":
                selected = (selected - 1) % len(options)
            elif char.isdigit() and 1 <= int(char) <= len(options):
                selected = int(char) - 1
            else:
                continue
            draw()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        if not static:
            write_frame(sys.stdout, SHOW_CURSOR + "\r" + CLEAR_EOL)
