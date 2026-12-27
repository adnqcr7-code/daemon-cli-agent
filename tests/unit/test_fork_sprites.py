from daemon.ui.fork_sprites import (
    ANIMATIONS,
    CANVAS_H,
    CANVAS_W,
    IDLE_VARIANTS,
    LOOPS,
    PALETTE,
    ForkPose,
    render_fork,
)

REQUIRED = [
    "startup", "idle", "thinking", "coding", "reading", "searching",
    "running", "permission", "success", "error", "debugging",
    "sleeping", "waking", "spawn", "merge", "shutdown",
]


def _all_poses():
    yield ForkPose()
    for frames in ANIMATIONS.values():
        for kwargs, _ in frames:
            yield ForkPose(**kwargs)


def test_canvas_consistent_and_palette_only():
    for pose in _all_poses():
        rows = render_fork(pose)
        assert len(rows) == CANVAS_H
        assert all(len(row) == CANVAS_W for row in rows)
        assert set("".join(rows)) <= PALETTE


def test_required_and_extra_animations_exist():
    for name in REQUIRED:
        assert name in ANIMATIONS, name
        assert len(ANIMATIONS[name]) > 2, name
    extras = set(ANIMATIONS) - set(REQUIRED) - set(IDLE_VARIANTS)
    assert len(extras) >= 5


def test_durations_positive_and_varied():
    for frames in ANIMATIONS.values():
        assert all(duration > 0 for _, duration in frames)
    startup = [d for _, d in ANIMATIONS["startup"]]
    assert len(set(startup)) > 1  # variable frame durations


def test_eye_variants_render_differently():
    renders = {
        eye: render_fork(ForkPose(eye=eye))
        for eye in ("open", "blink", "happy", "x", "narrow", "up",
                    "left", "right", "terminal", "question", "sleep",
                    "wink")
    }
    assert len(set(renders.values())) == len(renders)


def test_blink_and_sleep_remove_white_eyes():
    assert "W" in "".join(render_fork(ForkPose(eye="open")))
    assert "W" not in "".join(render_fork(ForkPose(eye="blink")))
    assert "W" not in "".join(render_fork(
        ForkPose(eye="sleep", particles="")))


def test_x_eyes_and_terminal_eyes():
    x = "".join(render_fork(ForkPose(eye="x")))
    assert x.count("W") >= 8
    terminal = "".join(render_fork(ForkPose(eye="terminal")))
    assert "C" in terminal


def test_squash_changes_silhouette():
    def filled(squash):
        rows = render_fork(ForkPose(squash=squash))
        return sum(ch != "." for row in rows for ch in row)

    def top_row(squash):
        rows = render_fork(ForkPose(squash=squash))
        return next(i for i, row in enumerate(rows) if set(row) != {"."})

    assert filled(0.8) != filled(1.15)
    assert top_row(0.8) > top_row(1.15)  # crouch lower, stretch taller


def test_walk_offset_shifts_sprite():
    def centroid(offset):
        rows = render_fork(ForkPose(offset_x=offset))
        xs = [x for row in rows for x, ch in enumerate(row) if ch != "."]
        return sum(xs) / len(xs)

    assert centroid(3) > centroid(0) > centroid(-3)


def test_tail_and_horn_variants_differ():
    tails = {render_fork(ForkPose(tail=t)) for t in
             ("wag0", "wag2", "curl", "pulse", "droop", "heart", "wave")}
    assert len(tails) == 7
    horns = {render_fork(ForkPose(horn=h)) for h in
             ("normal", "perk", "droop")}
    assert len(horns) == 3


def test_feet_and_hands_and_particles():
    feet = {render_fork(ForkPose(feet=f)) for f in
            ("stand", "walk1", "walk2", "tap", "jump", "tuck")}
    assert len(feet) >= 5
    assert render_fork(ForkPose(hands=True)) != render_fork(ForkPose())
    for kind in ("sparkle", "thought", "zzz", "energy", "question",
                 "sweat"):
        assert render_fork(ForkPose(particles=kind)) != render_fork(ForkPose())


def test_loops_and_idle_variants_valid():
    assert LOOPS <= set(ANIMATIONS)
    assert "idle" in LOOPS and "thinking" in LOOPS
    assert all(name in ANIMATIONS for name in IDLE_VARIANTS)
    assert len(IDLE_VARIANTS) >= 3


def test_success_has_anticipation_jump_landing():
    frames = ANIMATIONS["success"]
    squashes = [kw.get("squash", 1.0) for kw, _ in frames]
    dys = [kw.get("body_dy", 0) for kw, _ in frames]
    assert squashes[0] < 1.0            # anticipation crouch
    assert min(dys) <= -2               # jump
    assert any(s < 1.0 for s in squashes[2:])  # landing compression


def test_startup_walks_in_and_shutdown_dissolves():
    assert ANIMATIONS["startup"][0][0]["offset_x"] < 0
    assert ANIMATIONS["shutdown"][-1][0].get("offset_x", 0) > 0
    last = render_fork(ForkPose(**ANIMATIONS["shutdown"][-1][0]))
    first = render_fork(ForkPose(**ANIMATIONS["shutdown"][0][0]))
    def filled(rows):
        return sum(ch != "." for r in rows for ch in r)
    assert filled(last) < filled(first)
