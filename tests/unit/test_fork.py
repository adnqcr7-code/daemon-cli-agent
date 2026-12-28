from daemon.ui import fork


def test_small_fork_is_much_smaller():
    assert len(fork.SMALL_ROWS[0]) <= 18
    assert len(fork.SMALL_ROWS) < len(fork.FULL_ROWS)


def test_walk_frames_end_with_blink_cycle():
    frames = fork.walk_frames()
    assert frames[-1] == fork.SMALL_ROWS
    assert any("W" not in "".join(f) for f in frames)  # blink frame


def test_thinking_tail_wags():
    assert fork.thinking_frame(0).plain != fork.thinking_frame(1).plain
    assert "thinking" in fork.thinking_frame(0).plain


def test_celebration_and_sleep_and_clones():
    assert any("✦" in line.plain for line in fork.celebration_lines())
    assert any("z" in line.plain.lower() for line in fork.sleep_lines())
    clones = fork.clone_lines(3, "sub-agent: reviewer")
    assert "reviewer" in clones[-1].plain
    assert max(line.cell_len for line in clones) > 20


def test_prompt_fork_tiny():
    assert fork.PROMPT_FORK.count("\n") == 1
