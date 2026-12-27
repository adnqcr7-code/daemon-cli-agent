"""Animation frames must not flicker: one atomic write per frame,
synchronized-output wrapped, overwrite-in-place (never clear-then-
print), cursor hidden while animating and restored after, identical
frames skipped, and lines cropped so they cannot wrap."""

import io
import re
import time

from rich.console import Console

from daemon.ui.motion import (
    BSU,
    CLEAR_EOL,
    ESU,
    HIDE_CURSOR,
    SHOW_CURSOR,
    Spinner,
    shimmer,
    write_frame,
)


class FakeStream:
    def __init__(self):
        self.writes = []

    def isatty(self):
        return True

    def write(self, text):
        self.writes.append(text)
        return len(text)

    def flush(self):
        pass


def _console(width=80):
    return Console(file=io.StringIO(), force_terminal=True,
                   width=width, soft_wrap=False, highlight=False)


def test_write_frame_is_one_atomic_synchronized_write():
    stream = FakeStream()
    write_frame(stream, "\rhello" + CLEAR_EOL)
    assert stream.writes == [BSU + "\rhello" + CLEAR_EOL + ESU]


def test_spinner_frame_overwrites_in_place_never_clears_first():
    stream = FakeStream()
    spinner = Spinner(_console(), stream=stream)
    spinner._draw(0, 1.0)
    assert len(stream.writes) == 1
    frame = stream.writes[0]
    assert frame.startswith(BSU + HIDE_CURSOR + "\r")
    assert frame.endswith(CLEAR_EOL + ESU)
    # The old flicker: "\r\x1b[K" blanked the line before printing.
    assert "\r" + CLEAR_EOL not in frame


def test_spinner_skips_identical_frames():
    stream = FakeStream()
    spinner = Spinner(_console(), stream=stream)
    spinner._draw(0, 1.0)
    spinner._draw(0, 1.0)
    assert len(stream.writes) == 1


def test_spinner_line_is_cropped_to_terminal_width():
    stream = FakeStream()
    spinner = Spinner(_console(width=30), label="x" * 200,
                      stream=stream)
    spinner._draw(0, 1.0)
    visible = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", stream.writes[0])
    assert len(visible.strip("\r")) <= 29


def test_spinner_hides_cursor_and_restores_it_on_stop():
    stream = FakeStream()
    spinner = Spinner(_console(), stream=stream)
    spinner.start()
    time.sleep(0.05)
    spinner.stop()
    joined = "".join(stream.writes)
    assert HIDE_CURSOR in joined
    assert stream.writes[-1] == BSU + "\r" + CLEAR_EOL \
        + SHOW_CURSOR + ESU
    # Every write is a complete synchronized frame.
    for write in stream.writes:
        assert write.startswith(BSU) and write.endswith(ESU)


def test_shimmer_is_gentle_not_flashing():
    # Brightness across the wave stays in a narrow band, so the
    # word does not pulse dark->bright every frame.
    levels = []
    for tick in (0.0, 0.7, 1.4, 2.1, 2.8):
        text = shimmer("Conjuring…", tick)
        for span in text.spans:
            match = re.search(r"#([0-9a-f]{2})", span.style)
            if match:
                levels.append(int(match.group(1), 16))
    assert levels and max(levels) - min(levels) <= 90
