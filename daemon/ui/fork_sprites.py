"""Fork's parametric sprite rig and animation library.

Fork is drawn, not stored: every frame is generated from a
:class:`ForkPose` (eyes, squash, lean, horns, feet, tail, hands,
particles) onto a fixed 22x13 pixel canvas. That makes body parts
move independently -- tail lags the body, horns follow through,
eyes scan -- and lets the animation engine blend/interrupt poses
instead of swapping static sprites.

Palette chars (engine maps them to true colour):
    P body violet   S shadow violet   D outline   B face black
    W lavender eyes Y sparkle yellow  C cyan      . transparent
"""

from __future__ import annotations

import math
from dataclasses import dataclass

CANVAS_W = 26
CANVAS_H = 16
PALETTE = set("PSDBWYC.")


@dataclass
class ForkPose:
    eye: str = "open"        # open|blink|happy|x|narrow|up|left|right|
    #                          terminal|question|sleep|wink
    eye_dx: int = 0
    body_dy: int = 0
    squash: float = 1.0      # 0.8 (crouch) .. 1.15 (stretch)
    lean: int = 0
    horn: str = "normal"     # normal|perk|droop
    feet: str = "stand"      # stand|walk1|walk2|tap|jump|tuck
    tail: str = "wag1"       # wag0|wag1|wag2|wag3|curl|pulse|droop|
    #                          heart|wave
    hands: bool = False
    particles: str = ""      # sparkle|thought|zzz|energy|question|
    #                          sweat|dissolve1|dissolve2|dissolve3
    glitch: bool = False
    offset_x: int = 0


# ------------------------------------------------------------------ eyes
# Patterns are (dx, dy, char) around each eye centre.
_EYES: dict[str, tuple[list, list]] = {
    "open": ([(-1, -1, "W"), (0, -1, "W"), (-1, 0, "W"), (0, 0, "W"),
              (-1, 1, "W"), (0, 1, "W")],
             [(0, -1, "W"), (1, -1, "W"), (0, 0, "W"), (1, 0, "W"),
              (0, 1, "W"), (1, 1, "W")]),
    "scared": ([(-1, -1, "W"), (0, -1, "W"), (1, -1, "W"),
                (-1, 0, "W"), (1, 0, "W"),
                (-1, 1, "W"), (0, 1, "W"), (1, 1, "W")],
               [(-1, -1, "W"), (0, -1, "W"), (1, -1, "W"),
                (-1, 0, "W"), (1, 0, "W"),
                (-1, 1, "W"), (0, 1, "W"), (1, 1, "W")]),
    "love": ([(-1, -1, "P"), (1, -1, "P"), (-1, 0, "P"), (0, 0, "W"),
              (1, 0, "P"), (0, 1, "P")],
             [(-1, -1, "P"), (1, -1, "P"), (-1, 0, "P"), (0, 0, "W"),
              (1, 0, "P"), (0, 1, "P")]),
    "blink": ([(-1, 0, "S"), (0, 0, "S"), (1, 0, "S")],
              [(-1, 0, "S"), (0, 0, "S"), (1, 0, "S")]),
    "sleep": ([(-1, -1, "S"), (0, 0, "S"), (1, -1, "S")],
              [(-1, -1, "S"), (0, 0, "S"), (1, -1, "S")]),
    "happy": ([(-1, 0, "W"), (0, -1, "W"), (1, 0, "W")],
              [(-1, 0, "W"), (0, -1, "W"), (1, 0, "W")]),
    "x": ([(-1, -1, "W"), (1, -1, "W"), (-1, 0, "W"), (0, 0, "W"),
           (1, 0, "W"), (-1, 1, "W"), (1, 1, "W")],
          [(-1, -1, "W"), (1, -1, "W"), (-1, 0, "W"), (0, 0, "W"),
           (1, 0, "W"), (-1, 1, "W"), (1, 1, "W")]),
    "narrow": ([(-1, 0, "W"), (0, 0, "W")], [(0, 0, "W"), (1, 0, "W")]),
    "up": ([(0, -1, "W"), (0, 0, "W")], [(0, -1, "W"), (0, 0, "W")]),
    "left": ([(0, -1, "W"), (0, 0, "W")], [(0, -1, "W"), (0, 0, "W")]),
    "right": ([(0, -1, "W"), (0, 0, "W")], [(0, -1, "W"), (0, 0, "W")]),
    "terminal": ([(-1, -1, "C"), (0, 0, "C"), (-1, 1, "C")],
                 [(-1, 1, "C"), (0, 1, "C"), (1, 1, "C")]),
    "question": ([(-1, -1, "W"), (0, -1, "W"), (1, 0, "W"), (0, 1, "W")],
                 [(0, 0, "W")]),
    "wink": ([(-1, 0, "S"), (0, 0, "S"), (1, 0, "S")],
             [(0, -1, "W"), (0, 0, "W")]),
}
_EYE_SHIFT = {"up": (0, -1), "left": (-2, 0), "right": (2, 0)}


def render_fork(pose: ForkPose) -> tuple[str, ...]:
    """Draw one Fork frame. Always CANVAS_W x CANVAS_H, palette only."""
    grid = [["."] * CANVAS_W for _ in range(CANVAS_H)]
    squash = min(1.15, max(0.8, pose.squash))
    cx = 10
    bottom = 13 + pose.body_dy
    height = max(6, round(9 * squash))
    top = bottom - height
    hw = max(6, min(8, round(7 / math.sqrt(squash))))

    def put(x: int, y: int, ch: str, *, lean: bool = True) -> None:
        if lean and pose.lean:
            # Top of the body leans most; feet stay planted.
            span = max(1, bottom - top)
            x += round(pose.lean * max(0, bottom - y) / span)
        x += pose.offset_x
        y += 0  # body_dy already folded into top/bottom
        if 0 <= x < CANVAS_W and 0 <= y < CANVAS_H:
            grid[y][x] = ch

    # ---- tail (drawn first, body overlaps its base) -------------------
    _draw_tail(put, pose, cx, hw, bottom)

    # ---- horns ---------------------------------------------------------
    _draw_horns(put, pose, cx, hw, top)

    # ---- body ----------------------------------------------------------
    for y in range(top, bottom + 1):
        # Rounded corners: narrow the top and bottom rows.
        inset = 2 if y in (top, bottom) else (1 if y in (top + 1, bottom - 1) else 0)
        for x in range(cx - hw + inset, cx + hw - inset + 1):
            edge = (x in (cx - hw + inset, cx + hw - inset)
                    or y in (top, bottom))
            if edge:
                ch = "D"
            elif x == cx + hw - 1 or (y == bottom - 1 and x > cx + 1):
                ch = "S"          # shadow on right + belly
            else:
                ch = "P"
            put(x, y, ch)

    # ---- face ----------------------------------------------------------
    face_top, face_bottom = top + 2, bottom - 2
    for y in range(face_top, face_bottom + 1):
        for x in range(cx - hw + 3, cx + hw - 2):
            put(x, y, "B")
    eye_y = (face_top + face_bottom) // 2
    shift_x, shift_y = _EYE_SHIFT.get(pose.eye, (0, 0))
    left_pat, right_pat = _EYES.get(pose.eye, _EYES["open"])
    for centre, pattern in ((cx - 3, left_pat), (cx + 3, right_pat)):
        for dx, dy, ch in pattern:
            put(centre + dx + pose.eye_dx + shift_x, eye_y + dy + shift_y, ch)

    # ---- hands ---------------------------------------------------------
    if pose.hands:
        # Rapid typing: hand height follows lean so frames alternate.
        lift = 1 if pose.lean else 0
        for hx, hy in ((cx - hw - 1, bottom - 2 - lift),
                       (cx + hw + 1, bottom - 2 - (1 - lift))):
            put(hx, hy, "D")
            put(hx, hy + 1, "P")

    # ---- feet ----------------------------------------------------------
    _draw_feet(put, pose, cx, bottom)

    # ---- particles -----------------------------------------------------
    _draw_particles(put, pose, cx, top)

    rows = ["".join(row) for row in grid]

    # ---- glitch: row slices shift + colour bleed -----------------------
    if pose.glitch:
        out = []
        for index, row in enumerate(rows):
            if index % 3 == 1:
                row = row[1:] + "."
            elif index % 3 == 2:
                row = "." + row[:-1]
            out.append(row.replace("P", "C", 2))
        rows = out

    # ---- dissolve (shutdown): pixels scatter away ---------------------
    if pose.particles.startswith("dissolve"):
        level = int(pose.particles[-1])
        keep = {1: 0.65, 2: 0.35, 3: 0.12}.get(level, 0.5)
        rows = [
            "".join(
                ch if ch == "." or ((x * 7 + y * 13) % 10) / 10 < keep
                else ("S" if (x + y) % 3 == 0 else ".")
                for x, ch in enumerate(row))
            for y, row in enumerate(rows)
        ]

    return tuple(rows)


def _draw_horns(put, pose, cx, hw, top) -> None:
    """Original curved horns: thick base, sweep out, tip curves in."""
    for side in (-1, 1):
        base = cx + side * (hw - 2)
        if pose.horn == "perk":
            cells = [(0, 0, "D"), (side, 0, "D"), (0, -1, "P"),
                     (side, -1, "P"), (side * 2, -2, "P"),
                     (side, -2, "P"), (side * 2, -3, "S"),
                     (side, -3, "P"), (side, -4, "D"), (0, -4, "P")]
        elif pose.horn == "droop":
            cells = [(0, 0, "D"), (side, 0, "D"), (side * 2, -1, "P"),
                     (side * 3, -1, "P"), (side * 3, 0, "D"),
                     (side * 4, 1, "S")]
        else:
            cells = [(0, 0, "D"), (side, 0, "D"), (0, -1, "P"),
                     (side, -1, "P"), (side * 2, -1, "S"),
                     (side, -2, "P"), (side * 2, -2, "P"),
                     (side * 2, -3, "S"), (side, -3, "P"),
                     (side, -4, "P"), (0, -4, "D")]
        for dx, dy, ch in cells:
            put(base + dx, top + dy, ch)


def _draw_feet(put, pose, cx, bottom) -> None:
    feet = {
        # (left_dx, left_dy, right_dx, right_dy) from body bottom
        "stand": (-4, 1, 3, 1),
        "walk1": (-5, 1, 2, 0),
        "walk2": (-3, 0, 4, 1),
        "tap": (-4, 1, 3, 0),
        "jump": (-5, 0, 4, 0),
        "tuck": (-3, 0, 2, 0),
    }.get(pose.feet, (-4, 1, 3, 1))
    for dx, dy in ((feet[0], feet[1]), (feet[2], feet[3])):
        put(cx + dx, bottom + dy, "D")
        put(cx + dx + 1, bottom + dy, "S")
        if pose.feet in ("stand", "walk1", "walk2", "tap") and dy == 1:
            put(cx + dx, bottom + dy + 1, "D")
            put(cx + dx + 1, bottom + dy + 1, "D")


def _draw_tail(put, pose, cx, hw, bottom) -> None:
    base_x, base_y = cx + hw - 1, bottom - 1
    # Tip position per tail state; wag phases swing it like a pendulum.
    tips = {
        "wag0": (5, -3), "wag1": (5, -4), "wag2": (6, -5),
        "wag3": (5, -4), "curl": (3, -5), "pulse": (5, -4),
        "droop": (5, 0), "heart": (5, -5), "wave": (6, -6),
    }
    tip_dx, tip_dy = tips.get(pose.tail, (5, -4))
    # Curved shaft from base to tip (quadratic-ish steps).
    steps = 5
    for i in range(steps + 1):
        t = i / steps
        x = round(base_x + tip_dx * t)
        y = round(base_y + tip_dy * t * t + (1 - t) * 0)
        ch = "S" if i % 2 else "P"
        if pose.tail == "pulse" and i in (2, 4):
            ch = "C"                       # energy travelling up the tail
        put(x, y, ch, lean=False)
        put(x, y + 1, "D", lean=False)
    tip_x, tip_y = base_x + tip_dx, base_y + tip_dy
    if pose.tail == "heart":
        for dx, dy, ch in ((-1, 0, "P"), (1, 0, "P"), (0, 0, "W"),
                           (-1, 1, "P"), (0, 1, "P"), (1, 1, "P"),
                           (0, 2, "P")):
            put(tip_x + dx, tip_y + dy, ch, lean=False)
    else:
        # Distinctive arrowhead tip (diamond spade).
        for dx, dy, ch in ((0, -2, "D"), (-1, -1, "P"), (0, -1, "P"),
                           (1, -1, "D"), (-2, 0, "P"), (-1, 0, "P"),
                           (0, 0, "P"), (1, 0, "P"), (2, 0, "D"),
                           (-1, 1, "S"), (0, 1, "P"), (1, 1, "D"),
                           (0, 2, "D")):
            put(tip_x + dx, tip_y + dy, ch, lean=False)


def _draw_particles(put, pose, cx, top) -> None:
    kind = pose.particles
    if kind == "sparkle":
        for x, y, ch in ((1, 1, "Y"), (18, 0, "Y"), (20, 3, "C"),
                         (0, 4, "C"), (15, 1, "Y")):
            put(x, y, ch, lean=False)
    elif kind == "thought":
        for x, y, ch in ((16, 3, "C"), (18, 2, "C"), (20, 1, "W"),
                         (19, 0, "C")):
            put(x, y, ch, lean=False)
    elif kind == "zzz":
        for x, y, ch in ((17, 2, "S"), (18, 2, "S"), (18, 3, "S"),
                         (19, 1, "W"), (20, 1, "W"), (20, 2, "W"),
                         (21, 0, "W")):
            put(x, y, ch, lean=False)
    elif kind == "energy":
        for x, y, ch in ((0, 3, "C"), (0, 4, "Y"), (21, 2, "C"),
                         (21, 3, "Y"), (2, 0, "C")):
            put(x, y, ch, lean=False)
    elif kind == "question":
        for x, y, ch in ((17, 0, "Y"), (18, 0, "Y"), (18, 1, "Y"),
                         (17, 2, "Y"), (17, 4, "Y")):
            put(x, y, ch, lean=False)
    elif kind == "bug":
        for x, y, ch in ((cx - 6, top - 2, "C"), (cx - 5, top - 3, "C"),
                         (cx - 7, top - 3, "Y"), (cx - 4, top - 2, "C")):
            put(x, y, ch, lean=False)
    elif kind == "file":
        for x, y, ch in ((cx + 6, top + 2, "W"), (cx + 7, top + 2, "W"),
                         (cx + 6, top + 3, "W"), (cx + 7, top + 3, "C"),
                         (cx + 6, top + 4, "W"), (cx + 7, top + 4, "W")):
            put(x, y, ch, lean=False)
    elif kind == "sweat":
        for x, y, ch in ((0, 5, "C"), (0, 7, "C"), (17, 4, "C")):
            put(x, y, ch, lean=False)


# ------------------------------------------------------------- animations
# (pose_kwargs, duration_ms). Tail/horn states deliberately lag the
# body by one frame in several sequences (secondary motion).
def _seq(*frames):
    return list(frames)


ANIMATIONS: dict[str, list[tuple[dict, int]]] = {
    "startup": _seq(
        ({"offset_x": -16, "feet": "walk1", "tail": "wag0"}, 110),
        ({"offset_x": -12, "feet": "walk2", "body_dy": -1, "tail": "wag1"}, 110),
        ({"offset_x": -8, "feet": "walk1", "tail": "wag2"}, 110),
        ({"offset_x": -4, "feet": "walk2", "body_dy": -1, "tail": "wag1"}, 110),
        ({"offset_x": -1, "feet": "walk1", "tail": "wag0"}, 120),
        ({"feet": "stand", "eye": "left", "tail": "wag1"}, 260),
        ({"eye": "right", "horn": "perk", "tail": "wag2"}, 260),
        ({"eye": "open", "horn": "perk", "squash": 1.08,
          "particles": "sparkle", "tail": "wag3"}, 220),
        ({"eye": "happy", "squash": 0.94, "tail": "wag2"}, 160),
        ({"eye": "open", "squash": 1.0, "tail": "wag1"}, 300),
    ),
    "idle": _seq(
        ({"squash": 1.0, "tail": "wag1"}, 420),
        ({"squash": 1.03, "tail": "wag2"}, 420),
        ({"squash": 1.0, "eye": "blink", "tail": "wag3"}, 140),
        ({"squash": 0.98, "tail": "wag2"}, 420),
        ({"squash": 1.0, "tail": "wag1"}, 420),
    ),
    "idle_glance": _seq(
        ({"eye": "left", "lean": -1, "tail": "wag1"}, 500),
        ({"eye": "left", "eye_dx": -1, "tail": "wag2"}, 500),
        ({"eye": "blink", "tail": "wag1"}, 140),
        ({"eye": "open", "tail": "wag2"}, 500),
    ),
    "idle_tap": _seq(
        ({"feet": "tap", "eye": "right", "tail": "wag2"}, 180),
        ({"feet": "stand", "tail": "wag3"}, 180),
        ({"feet": "tap", "tail": "wag2"}, 180),
        ({"feet": "stand", "eye": "blink", "tail": "wag1"}, 300),
    ),
    "idle_yawn": _seq(
        ({"eye": "narrow", "squash": 0.97, "horn": "droop"}, 350),
        ({"eye": "sleep", "squash": 1.1, "horn": "droop",
          "particles": "zzz"}, 500),
        ({"eye": "blink", "squash": 0.95, "tail": "droop"}, 300),
        ({"eye": "open", "squash": 1.0}, 350),
    ),
    "thinking": _seq(
        ({"eye": "up", "lean": -1, "tail": "curl"}, 380),
        ({"eye": "up", "eye_dx": 1, "lean": -1, "tail": "curl",
          "particles": "thought"}, 380),
        ({"eye": "up", "lean": 0, "tail": "wag2",
          "particles": "thought"}, 380),
        ({"eye": "blink", "lean": -1, "tail": "curl"}, 140),
        ({"eye": "up", "eye_dx": -1, "tail": "curl",
          "particles": "thought"}, 380),
    ),
    "coding": _seq(
        ({"eye": "terminal", "hands": True, "lean": -1,
          "squash": 0.98, "tail": "wag1"}, 130),
        ({"eye": "terminal", "hands": True, "lean": 1,
          "body_dy": -1, "tail": "wag2"}, 130),
        ({"eye": "terminal", "hands": True, "lean": -1,
          "tail": "wag1"}, 130),
        ({"eye": "narrow", "hands": True, "lean": 1,
          "squash": 0.98, "tail": "wag2"}, 130),
        ({"eye": "terminal", "hands": True, "lean": 0,
          "particles": "energy", "tail": "pulse"}, 180),
    ),
    "reading": _seq(
        ({"eye_dx": -3, "tail": "wag1"}, 240),
        ({"eye_dx": -1, "body_dy": 0, "tail": "wag1"}, 240),
        ({"eye_dx": 1, "tail": "wag2"}, 240),
        ({"eye_dx": 3, "squash": 0.98, "tail": "wag2"}, 280),
        ({"eye": "blink", "eye_dx": 3, "tail": "wag1"}, 130),
        ({"eye_dx": -3, "squash": 1.0, "tail": "wag1"}, 240),
    ),
    "searching": _seq(
        ({"lean": 1, "eye": "left", "horn": "perk", "tail": "wag2"}, 300),
        ({"lean": 1, "eye": "right", "horn": "perk", "tail": "wag3"}, 300),
        ({"lean": 0, "eye_dx": 2, "horn": "perk",
          "particles": "question", "tail": "wag2"}, 300),
        ({"lean": 1, "eye": "left", "tail": "wag1"}, 300),
    ),
    "running": _seq(
        ({"eye": "narrow", "lean": 1, "tail": "pulse",
          "particles": "energy"}, 200),
        ({"eye": "narrow", "lean": 1, "squash": 0.97, "tail": "wag2",
          "particles": "energy"}, 200),
        ({"eye": "narrow", "lean": 0, "tail": "pulse"}, 200),
        ({"eye": "blink", "lean": 1, "tail": "wag3",
          "particles": "energy"}, 130),
    ),
    "permission": _seq(
        ({"eye": "question", "horn": "perk", "tail": "wag1",
          "particles": "question"}, 600),
        ({"eye": "blink", "tail": "wag2"}, 160),
        ({"eye": "question", "lean": -1, "tail": "wag1",
          "particles": "question"}, 600),
        ({"eye": "open", "feet": "tap", "tail": "wag2"}, 300),
    ),
    "success": _seq(
        ({"squash": 0.85, "eye": "narrow", "horn": "droop",
          "tail": "droop"}, 180),                       # anticipation
        ({"squash": 1.12, "body_dy": -2, "feet": "jump",
          "eye": "happy", "horn": "perk", "tail": "wag3"}, 160),
        ({"squash": 1.05, "body_dy": -3, "feet": "jump",
          "eye": "happy", "particles": "sparkle", "tail": "wave"}, 220),
        ({"squash": 0.88, "body_dy": 0, "eye": "happy",
          "particles": "sparkle", "tail": "wag2"}, 160),  # landing
        ({"squash": 1.04, "eye": "open", "tail": "wag1"}, 180),
        ({"squash": 1.0, "eye": "happy", "tail": "wag2"}, 320),
    ),
    "error": _seq(
        ({"offset_x": -2, "eye": "x", "horn": "perk",
          "particles": "sweat", "tail": "droop"}, 180),
        ({"offset_x": -1, "eye": "x", "glitch": True}, 120),
        ({"lean": -1, "eye": "x", "glitch": True}, 120),
        ({"lean": 1, "eye": "blink", "particles": "sweat"}, 160),
        ({"lean": -1, "eye": "narrow"}, 160),
        ({"lean": 0, "eye": "open", "squash": 0.96,
          "tail": "droop"}, 300),
        ({"eye": "open", "squash": 1.0, "tail": "wag1"}, 300),
    ),
    "debugging": _seq(
        ({"eye": "narrow", "lean": 1, "horn": "droop",
          "tail": "curl"}, 450),
        ({"eye": "narrow", "eye_dx": -2, "lean": 1,
          "tail": "curl"}, 450),
        ({"eye": "narrow", "eye_dx": 2, "lean": 0,
          "particles": "question", "tail": "wag1"}, 450),
        ({"eye": "blink", "lean": 1, "tail": "curl"}, 140),
    ),
    "sleeping": _seq(
        ({"eye": "narrow", "squash": 0.97, "horn": "droop",
          "tail": "droop"}, 600),
        ({"eye": "blink", "squash": 0.94, "horn": "droop",
          "tail": "curl"}, 600),
        ({"eye": "sleep", "squash": 0.9, "horn": "droop",
          "tail": "curl", "particles": "zzz"}, 900),
        ({"eye": "sleep", "squash": 0.92, "tail": "curl",
          "particles": "zzz"}, 900),
        ({"eye": "sleep", "squash": 0.9, "tail": "curl",
          "particles": "zzz"}, 900),
    ),
    "waking": _seq(
        ({"eye": "sleep", "squash": 0.9, "horn": "droop",
          "tail": "curl", "particles": "zzz"}, 300),
        ({"eye": "blink", "squash": 0.96, "tail": "droop"}, 220),
        ({"eye": "open", "squash": 1.14, "horn": "perk",
          "feet": "tuck", "tail": "wave"}, 320),        # stretch
        ({"lean": -1, "eye": "blink", "squash": 1.02}, 140),
        ({"lean": 1, "eye": "open", "tail": "wag2"}, 140),
        ({"eye": "happy", "squash": 1.0, "tail": "wag1",
          "particles": "sparkle"}, 320),
    ),
    "spawn": _seq(
        ({"squash": 0.85, "eye": "narrow", "horn": "droop",
          "tail": "curl"}, 200),
        ({"squash": 1.12, "body_dy": -1, "eye": "happy",
          "horn": "perk", "particles": "sparkle", "tail": "wave"}, 180),
        ({"squash": 0.92, "eye": "happy", "particles": "energy",
          "tail": "pulse"}, 180),
        ({"squash": 1.0, "eye": "open", "particles": "sparkle",
          "tail": "wag2"}, 300),
    ),
    "merge": _seq(
        ({"eye": "happy", "particles": "sparkle", "tail": "wave",
          "squash": 1.06}, 200),
        ({"squash": 0.9, "eye": "happy", "particles": "energy"}, 180),
        ({"squash": 1.08, "body_dy": -1, "feet": "jump",
          "eye": "happy", "tail": "wag3"}, 200),
        ({"squash": 1.0, "eye": "open", "tail": "wag1"}, 320),
    ),
    "shutdown": _seq(
        ({"eye": "happy", "tail": "wave", "horn": "perk"}, 350),
        ({"eye": "wink", "tail": "wave", "lean": 1}, 300),
        ({"offset_x": 3, "feet": "walk1", "tail": "wag2"}, 140),
        ({"offset_x": 7, "feet": "walk2", "body_dy": -1,
          "tail": "wag1"}, 140),
        ({"offset_x": 10, "feet": "walk1",
          "particles": "dissolve1"}, 220),
        ({"offset_x": 12, "eye": "happy",
          "particles": "dissolve2"}, 260),
        ({"offset_x": 13, "particles": "dissolve3"}, 320),
    ),
    # ---- extra personality -------------------------------------------
    "yawn": _seq(
        ({"eye": "narrow", "squash": 0.97, "horn": "droop"}, 300),
        ({"eye": "sleep", "squash": 1.1, "lean": -1,
          "particles": "zzz"}, 550),
        ({"eye": "blink", "squash": 0.94, "tail": "droop"}, 300),
        ({"eye": "open", "squash": 1.0, "tail": "wag1"}, 300),
    ),
    "sneeze": _seq(
        ({"eye": "narrow", "lean": -1, "squash": 0.96,
          "horn": "droop"}, 260),
        ({"eye": "blink", "lean": -1, "squash": 0.9}, 220),
        ({"eye": "x", "lean": 1, "body_dy": -1, "glitch": True,
          "particles": "sweat", "tail": "wave"}, 160),
        ({"eye": "blink", "squash": 0.95, "tail": "droop"}, 260),
        ({"eye": "open", "squash": 1.0, "tail": "wag1"}, 300),
    ),
    "dance": _seq(
        ({"lean": -1, "feet": "tap", "eye": "happy", "tail": "wag0"}, 170),
        ({"body_dy": -1, "feet": "jump", "eye": "happy",
          "tail": "wag2"}, 170),
        ({"lean": 1, "feet": "tap", "eye": "wink", "tail": "wag3"}, 170),
        ({"body_dy": -1, "feet": "jump", "eye": "happy",
          "particles": "sparkle", "tail": "wave"}, 170),
        ({"lean": 0, "squash": 0.92, "eye": "happy", "tail": "wag1"}, 200),
    ),
    "coffee": _seq(
        ({"eye": "sleep", "squash": 0.92, "horn": "droop",
          "tail": "droop"}, 350),
        ({"eye": "open", "horn": "perk", "particles": "energy",
          "tail": "pulse"}, 250),
        ({"eye": "happy", "squash": 1.1, "body_dy": -1,
          "feet": "jump", "particles": "energy", "tail": "wave"}, 250),
        ({"eye": "terminal", "hands": True, "lean": 1,
          "tail": "wag3"}, 300),
    ),
    "wink_heart": _seq(
        ({"eye": "open", "tail": "wag1"}, 300),
        ({"eye": "wink", "lean": 1, "tail": "heart"}, 450),
        ({"eye": "happy", "squash": 1.05, "tail": "heart",
          "particles": "sparkle"}, 450),
        ({"eye": "open", "tail": "wag2"}, 300),
    ),
    "stretch": _seq(
        ({"squash": 0.9, "eye": "blink", "horn": "droop"}, 280),
        ({"squash": 1.15, "horn": "perk", "feet": "tuck",
          "tail": "wave", "eye": "happy"}, 450),
        ({"squash": 1.05, "lean": -1, "tail": "wag3"}, 220),
        ({"squash": 1.0, "eye": "open", "tail": "wag1"}, 300),
    ),
    "spin": _seq(
        ({"lean": -1, "eye": "left", "tail": "wag0"}, 130),
        ({"squash": 0.9, "eye": "blink", "glitch": True,
          "tail": "curl"}, 130),
        ({"lean": 1, "eye": "right", "tail": "wag3"}, 130),
        ({"squash": 0.9, "eye": "x", "glitch": True,
          "particles": "sparkle"}, 130),
        ({"eye": "happy", "squash": 1.05, "tail": "wave"}, 280),
    ),
}

LOOPS: set[str] = {
    "idle", "idle_glance", "idle_tap", "thinking", "coding", "reading",
    "searching", "running", "permission", "debugging", "sleeping",
    "dance",
}

IDLE_VARIANTS: list[str] = ["idle", "idle_glance", "idle_tap", "idle_yawn"]


# Specialist animation modules override/extend the base library.
try:
    from .fork_anims import easter as _easter
    from .fork_anims import sleep_idle as _sleep_idle
    from .fork_anims import spawn as _spawn
    from .fork_anims import startup as _startup
    from .fork_anims import success_error as _success_error
    from .fork_anims import work as _work

    for _module in (_startup, _success_error, _sleep_idle, _work,
                    _spawn, _easter):
        ANIMATIONS.update(_module.ANIMATIONS)
        LOOPS.update(getattr(_module, "LOOPS", set()))
except ImportError:  # pragma: no cover - modules ship together
    pass
