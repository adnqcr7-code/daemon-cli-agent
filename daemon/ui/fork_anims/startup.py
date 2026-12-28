"""Fork startup animation: walks in, looks around, notices you, settles.

Choreography notes
------------------
- Walk-in is ease-out: big steps at 85ms decelerate to small steps at
  140ms, so Fork arrives instead of teleporting to a stop.
- Body bob (body_dy) alternates against the feet so each step has
  weight; lean=1 tips him into the motion.
- Secondary motion lags one frame: the tail wag phase trails the
  feet, and the horns stay relaxed while walking, perking only when
  he notices the user.
- Arrival has overshoot (+1px past the mark), then a squash (0.92)
  and rebound (1.05) before settling — classic stop physics.
- Look-around is eyes-first (left, blink, right) with holds long
  enough to read as curiosity, not a glitch.
- The notice beat: anticipation crouch, tiny hop with sparkles,
  landing squash, happy blink, then tail curl -> wag as he settles
  beside the wordmark.
"""

ANIMATIONS = {
    "startup": [
        # --- walk in: ease-out steps, bob against feet, tail lagging
        ({"offset_x": -18, "feet": "walk1", "lean": 1, "tail": "wag0",
          "eye": "right", "eye_dx": 1}, 85),
        ({"offset_x": -14, "feet": "walk2", "body_dy": -1, "lean": 1,
          "tail": "wag1", "eye": "right", "eye_dx": 1}, 85),
        ({"offset_x": -10, "feet": "walk1", "lean": 1, "tail": "wag2",
          "eye": "right", "eye_dx": 1}, 90),
        ({"offset_x": -7, "feet": "walk2", "body_dy": -1, "lean": 1,
          "tail": "wag3", "eye": "right", "eye_dx": 1}, 95),
        ({"offset_x": -4, "feet": "walk1", "lean": 1, "tail": "wag2",
          "eye": "open"}, 105),
        ({"offset_x": -2, "feet": "walk2", "body_dy": -1, "tail": "wag1",
          "eye": "open"}, 120),
        ({"offset_x": -1, "feet": "walk1", "tail": "wag0",
          "eye": "open"}, 140),
        # --- overshoot past the mark, squash stop, rebound
        ({"offset_x": 1, "feet": "stand", "squash": 0.96,
          "tail": "wag1"}, 110),
        ({"offset_x": 0, "feet": "stand", "squash": 0.92,
          "horn": "droop", "tail": "wag2"}, 130),
        ({"offset_x": 0, "feet": "stand", "squash": 1.05,
          "tail": "wag3"}, 140),
        # --- look around: left, blink, right
        ({"eye": "left", "eye_dx": -1, "lean": -1, "tail": "wag2"}, 260),
        ({"eye": "blink", "tail": "wag1"}, 90),
        ({"eye": "right", "eye_dx": 1, "lean": 1, "tail": "wag2"}, 260),
        # --- notices the user: crouch, hop, land, happy blink
        ({"eye": "open", "horn": "perk", "squash": 0.90,
          "feet": "tuck", "tail": "curl"}, 150),
        ({"eye": "happy", "horn": "perk", "squash": 1.08, "body_dy": -1,
          "feet": "jump", "tail": "wag3", "particles": "sparkle"}, 190),
        ({"eye": "open", "horn": "perk", "squash": 0.90,
          "feet": "stand", "tail": "wag2"}, 140),
        ({"eye": "happy", "squash": 0.97, "tail": "wag1"}, 210),
        # --- settle beside the wordmark: tail curl, then a content wag
        ({"eye": "open", "tail": "curl"}, 280),
        ({"eye": "open", "tail": "wag1"}, 340),
    ],
}

LOOPS = set()
