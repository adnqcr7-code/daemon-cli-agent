"""Fork at work: thinking, coding, reading, searching, running,
debugging, permission.

Seven seamless loops, redesigned around expressive eyes. Each loop
tells a tiny story with a musical rhythm, then lands back on its
first pose so the seam is invisible:

- thinking   4/4 drift: eyes wander the ceiling, tail curls in time,
             thought particles swell, then — blink — an idea perks
             his horns with a sparkle before he sinks back in.
- coding     fast 8ths: hands alternate via lean, body bobs on the
             beat, tail wags double-time, one happy flash of "it
             compiles" before the terminal eyes return.
- reading    a line of code: eyes sweep left→right in smooth steps,
             pause at the line end, blink-return to the next line,
             head bobbing down as he descends the file.
- searching  curious hops: leans in, looks far left, far right,
             horns perked, a small hop to a new vantage point.
- running    locked in: narrow eyes, energy pulses through the
             tail, tiny vibration offsets like a held rev.
- debugging  suspicious: leans close, slow narrow scan, pulls back
             when the bug particle appears, leans in again braver.
- permission patient: turns toward you, question eyes, slow tail,
             a hopeful foot tap, head tilt while he waits.

Pose dicts feed ForkPose(**kwargs); durations are milliseconds.
"""

from __future__ import annotations

ANIMATIONS: dict[str, list[tuple[dict, int]]] = {
    # ---------------------------------------------------------- thinking
    # Eyes up, drifting side to side like he's reading the ceiling.
    # Tail curls on the off-beats; thought particles pulse in/out.
    # Frame 7-8: the idea — blink, horns perk, sparkle — then he
    # deliberately sinks back into thought (loop seam = frame 1).
    "thinking": [
        ({"eye": "up", "eye_dx": -1, "lean": -1, "squash": 0.99,
          "tail": "curl"}, 420),
        ({"eye": "up", "eye_dx": 0, "lean": -1, "squash": 1.0,
          "tail": "curl", "particles": "thought"}, 420),
        ({"eye": "up", "eye_dx": 1, "lean": 0, "squash": 1.01,
          "tail": "wag2", "particles": "thought"}, 420),
        ({"eye": "up", "eye_dx": 2, "lean": 0, "squash": 1.0,
          "tail": "curl", "particles": "thought"}, 420),
        ({"eye": "blink", "eye_dx": 2, "lean": -1, "squash": 0.98,
          "tail": "curl"}, 150),
        ({"eye": "up", "eye_dx": 0, "lean": -1, "squash": 1.0,
          "tail": "curl", "particles": "thought"}, 420),
        ({"eye": "open", "horn": "perk", "squash": 1.07,
          "particles": "sparkle", "tail": "wag3"}, 260),   # idea!
        ({"eye": "happy", "horn": "perk", "squash": 0.96,
          "particles": "sparkle", "tail": "wag2"}, 220),
        ({"eye": "up", "eye_dx": -1, "lean": -1, "squash": 0.99,
          "tail": "curl"}, 420),
    ],
    # ------------------------------------------------------------ coding
    # 130ms 8th notes. Hands alternate through lean (the rig lifts
    # the opposite hand), body bobs every other beat, tail wags in
    # 16ths (wag state advances every frame). One happy beat near
    # the end, then straight back to terminal eyes.
    "coding": [
        ({"eye": "terminal", "hands": True, "lean": -1,
          "squash": 0.98, "tail": "wag0"}, 130),
        ({"eye": "terminal", "hands": True, "lean": 1, "body_dy": -1,
          "squash": 1.0, "tail": "wag1"}, 130),
        ({"eye": "terminal", "eye_dx": 1, "hands": True, "lean": -1,
          "squash": 0.98, "tail": "wag2"}, 130),
        ({"eye": "terminal", "eye_dx": 1, "hands": True, "lean": 1,
          "body_dy": -1, "squash": 1.0, "tail": "wag3"}, 130),
        ({"eye": "narrow", "hands": True, "lean": -1,
          "squash": 0.97, "tail": "wag2"}, 130),
        ({"eye": "terminal", "eye_dx": -1, "hands": True, "lean": 1,
          "body_dy": -1, "squash": 1.0, "tail": "wag1"}, 130),
        ({"eye": "terminal", "hands": True, "lean": -1,
          "squash": 0.98, "tail": "wag0"}, 130),
        ({"eye": "happy", "hands": True, "lean": 0, "squash": 1.04,
          "horn": "perk", "particles": "energy", "tail": "pulse"}, 200),
        ({"eye": "terminal", "hands": True, "lean": 1, "body_dy": -1,
          "squash": 1.0, "tail": "wag1"}, 130),
        ({"eye": "blink", "hands": True, "lean": -1,
          "squash": 0.98, "tail": "wag0"}, 120),
    ],
    # ----------------------------------------------------------- reading
    # One line per loop: smooth 6-step sweep -3..+3 (ease: slower at
    # the ends), a beat at the line end, blink during the carriage
    # return, head drops a pixel on the new line then rises.
    "reading": [
        ({"eye_dx": -3, "lean": -1, "squash": 1.0, "tail": "wag1"}, 300),
        ({"eye_dx": -2, "lean": -1, "tail": "wag1"}, 220),
        ({"eye_dx": -1, "lean": 0, "tail": "wag2"}, 200),
        ({"eye_dx": 0, "lean": 0, "tail": "wag2"}, 200),
        ({"eye_dx": 1, "lean": 1, "tail": "wag1"}, 200),
        ({"eye_dx": 2, "lean": 1, "tail": "wag1"}, 220),
        ({"eye_dx": 3, "lean": 1, "squash": 0.98, "tail": "wag2"}, 340),
        ({"eye": "blink", "eye_dx": 3, "lean": 0,
          "body_dy": 1, "tail": "wag1"}, 150),          # return sweep
        ({"eye_dx": -3, "lean": -1, "body_dy": 1,
          "squash": 0.99, "tail": "wag1"}, 260),        # next line
        ({"eye_dx": -3, "lean": -1, "body_dy": 0,
          "squash": 1.0, "tail": "wag1"}, 200),
    ],
    # --------------------------------------------------------- searching
    # Lean in, look far left (hold), snap right (hold), question
    # particle, then a small hop sideways to check behind something
    # and hop back — curiosity with feet.
    "searching": [
        ({"lean": 1, "eye": "left", "eye_dx": -2, "horn": "perk",
          "squash": 0.98, "tail": "wag2"}, 340),
        ({"lean": 1, "eye": "left", "eye_dx": -3, "horn": "perk",
          "squash": 0.97, "tail": "wag3"}, 340),
        ({"lean": 1, "eye": "right", "eye_dx": 3, "horn": "perk",
          "squash": 1.02, "tail": "wag2"}, 300),        # snap right
        ({"lean": 1, "eye": "right", "eye_dx": 2, "horn": "perk",
          "particles": "question", "tail": "wag1"}, 380),
        ({"eye": "blink", "squash": 0.9, "feet": "tuck",
          "tail": "wag0"}, 140),                        # crouch
        ({"offset_x": 2, "body_dy": -2, "feet": "jump",
          "eye": "right", "eye_dx": 2, "horn": "perk",
          "squash": 1.06, "tail": "wag3"}, 200),        # hop over
        ({"offset_x": 2, "lean": 1, "eye": "left", "eye_dx": -2,
          "squash": 0.94, "tail": "wag2"}, 300),        # landing squash
        ({"offset_x": 0, "body_dy": -1, "feet": "jump",
          "eye": "open", "squash": 1.04, "tail": "wag1"}, 200),
        ({"lean": 1, "eye": "left", "eye_dx": -2, "horn": "perk",
          "squash": 0.98, "tail": "wag2"}, 340),
    ],
    # ----------------------------------------------------------- running
    # Held rev: narrow eyes never leave the road, energy particles
    # stream, tail pulses, body vibrates ±1px on alternating frames
    # with a squash shudder. One blink, instantly back to focus.
    "running": [
        ({"eye": "narrow", "lean": 1, "squash": 0.98,
          "tail": "pulse", "particles": "energy"}, 160),
        ({"eye": "narrow", "lean": 1, "offset_x": 1, "squash": 1.0,
          "tail": "wag3", "particles": "energy"}, 160),
        ({"eye": "narrow", "lean": 1, "squash": 0.97,
          "tail": "pulse", "particles": "energy"}, 160),
        ({"eye": "narrow", "lean": 1, "offset_x": -1, "body_dy": -1,
          "squash": 1.01, "tail": "wag2",
          "particles": "energy"}, 160),
        ({"eye": "blink", "lean": 1, "squash": 0.98,
          "tail": "pulse", "particles": "energy"}, 110),
        ({"eye": "narrow", "eye_dx": 1, "lean": 1, "squash": 1.0,
          "tail": "pulse", "particles": "energy"}, 160),
        ({"eye": "narrow", "eye_dx": 1, "lean": 1, "offset_x": 1,
          "squash": 0.97, "tail": "wag3",
          "particles": "energy"}, 160),
        ({"eye": "narrow", "lean": 1, "squash": 0.98,
          "tail": "pulse", "particles": "energy"}, 160),
    ],
    # --------------------------------------------------------- debugging
    # Suspicion arc: lean close, slow narrow scan left, scan right,
    # the bug appears — recoil, scared flash — then he leans back in
    # braver, tail curling like a question mark of its own.
    "debugging": [
        ({"eye": "narrow", "lean": 1, "horn": "droop",
          "squash": 0.98, "tail": "curl"}, 480),
        ({"eye": "narrow", "eye_dx": -2, "lean": 1,
          "horn": "droop", "tail": "curl"}, 480),
        ({"eye": "narrow", "eye_dx": -3, "lean": 1,
          "squash": 0.97, "tail": "curl"}, 480),
        ({"eye": "narrow", "eye_dx": 0, "lean": 1,
          "tail": "wag1"}, 420),
        ({"eye": "narrow", "eye_dx": 3, "lean": 1, "horn": "perk",
          "particles": "bug", "tail": "wag2"}, 420),     # found it
        ({"eye": "scared", "offset_x": -1, "lean": -1,
          "squash": 1.05, "horn": "perk",
          "particles": "bug", "tail": "droop"}, 260),    # recoil
        ({"eye": "blink", "offset_x": -1, "lean": 0,
          "squash": 0.96, "tail": "curl"}, 150),
        ({"eye": "narrow", "eye_dx": 2, "lean": 1,
          "squash": 0.98, "particles": "bug",
          "tail": "curl"}, 480),                        # braver
        ({"eye": "narrow", "eye_dx": 1, "lean": 1,
          "horn": "droop", "squash": 0.98, "tail": "curl"}, 480),
    ],
    # -------------------------------------------------------- permission
    # Turns toward you and waits: question eyes, head tilt one way,
    # patient blink, tilt the other way, one hopeful foot tap,
    # slow tail wag the whole time. Never impatient, slightly
    # pleading. Long holds — this loop should feel like waiting.
    "permission": [
        ({"eye": "question", "lean": -1, "horn": "perk",
          "squash": 1.0, "tail": "wag1",
          "particles": "question"}, 700),
        ({"eye": "question", "lean": -1, "eye_dx": 1,
          "horn": "perk", "tail": "wag2",
          "particles": "question"}, 700),
        ({"eye": "blink", "lean": -1, "squash": 0.98,
          "tail": "wag1"}, 170),
        ({"eye": "question", "lean": 1, "horn": "perk",
          "squash": 1.01, "tail": "wag0",
          "particles": "question"}, 700),                # tilt other way
        ({"eye": "open", "lean": 1, "feet": "tap",
          "tail": "wag1"}, 320),                        # hopeful tap
        ({"eye": "question", "lean": 0, "horn": "perk",
          "squash": 1.0, "tail": "wag2",
          "particles": "question"}, 700),
        ({"eye": "blink", "lean": 0, "squash": 0.98,
          "tail": "wag1"}, 170),
        ({"eye": "question", "lean": -1, "horn": "perk",
          "squash": 1.0, "tail": "wag1",
          "particles": "question"}, 700),
    ],
}

LOOPS: set[str] = {
    "thinking", "coding", "reading", "searching", "running",
    "debugging", "permission",
}
