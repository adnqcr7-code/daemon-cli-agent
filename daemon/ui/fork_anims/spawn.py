"""Fork's signature spawn, merge, and shutdown animations.

These are deliberately staged as little pieces of character acting:

* ``spawn`` is a held breath that becomes a trembling crouch, then a
  vertical burst.  The engine can reveal the miniature Forks on the
  landing/proud frames, so the split feels caused by Fork rather than
  by a UI element simply appearing.
* ``merge`` treats every returning clone as a physical absorption:
  Fork braces, compresses, rebounds a little larger, and repeats the
  pulse before settling with a satisfied blink.
* ``shutdown`` gives Fork time to notice the user, wave with his
  arrow tail, bow, turn away, walk off with a natural bob and lagging
  tail, then shrink into a trail of sparkles.

Each frame is ``(ForkPose kwargs, duration_ms)``.  Longer holds are
used for anticipation and landings; the tremble and burst accelerate.
"""

from __future__ import annotations

ANIMATIONS = {
    # ------------------------------------------------------------------
    # SPAWN — inhale, crouch, tremble, burst, land proud.
    # The clones should appear as Fork lands (frame 11) or, for a more
    # magical split, at the energy peak (frame 10).
    # ------------------------------------------------------------------
    "spawn": [
        # Notice the job: ears/horns up, eyes flick toward the work.
        ({"eye": "right", "eye_dx": 1, "horn": "perk",
          "tail": "wag2", "squash": 1.02}, 170),
        # Inhale.  The stretch is slow enough to read as gathering power;
        # the tail curls in as counterweight instead of wagging loosely.
        ({"eye": "up", "horn": "perk", "tail": "curl",
          "squash": 1.08, "body_dy": -1, "feet": "tap"}, 260),
        ({"eye": "up", "horn": "perk", "tail": "curl",
          "squash": 1.14, "body_dy": -1, "feet": "tuck"}, 300),
        # A tiny held beat at full inhale.  Narrow eyes sell concentration.
        ({"eye": "narrow", "horn": "perk", "tail": "curl",
          "squash": 1.12, "body_dy": -1, "feet": "tuck"}, 150),
        # Drop into the crouch.  Horns and tail follow through downward.
        ({"eye": "narrow", "horn": "droop", "tail": "droop",
          "squash": 0.88, "lean": -1, "feet": "stand"}, 190),
        # Tremble builds: alternating offsets, accelerating durations,
        # progressively deeper compression and a tightening tail curl.
        ({"eye": "narrow", "horn": "droop", "tail": "curl",
          "squash": 0.87, "lean": -1, "offset_x": -1}, 105),
        ({"eye": "narrow", "horn": "droop", "tail": "curl",
          "squash": 0.85, "lean": 1, "offset_x": 1}, 90),
        ({"eye": "blink", "horn": "droop", "tail": "pulse",
          "squash": 0.83, "lean": -1, "offset_x": -1,
          "particles": "energy"}, 75),
        ({"eye": "narrow", "horn": "droop", "tail": "pulse",
          "squash": 0.80, "lean": 1, "offset_x": 1,
          "particles": "energy"}, 65),
        # Burst: maximum stretch, tucked feet, horns snapped upward.
        ({"eye": "happy", "horn": "perk", "tail": "wave",
          "squash": 1.15, "body_dy": -3, "feet": "jump",
          "particles": "sparkle"}, 150),
        # Peak hang-time.  Energy replaces sparkles so the split has a
        # visible cause; the tail trails below the body.
        ({"eye": "happy", "horn": "perk", "tail": "droop",
          "squash": 1.10, "body_dy": -3, "feet": "tuck",
          "particles": "energy"}, 190),
        # Fall begins, body relaxing before impact.
        ({"eye": "open", "horn": "normal", "tail": "wag3",
          "squash": 1.03, "body_dy": -1, "feet": "jump"}, 120),
        # Landing compression.  This is the cleanest clone-reveal frame:
        # Fork hits the ground and the little Forks pop into existence.
        ({"eye": "happy", "horn": "droop", "tail": "wag0",
          "squash": 0.84, "lean": 1, "feet": "stand",
          "particles": "sparkle"}, 210),
        # Proud recovery: chest out, tail wave, pleased blink at the end.
        ({"eye": "happy", "horn": "perk", "tail": "wave",
          "squash": 1.07, "body_dy": -1, "feet": "tap",
          "particles": "sparkle"}, 240),
        ({"eye": "blink", "horn": "perk", "tail": "wave",
          "squash": 1.0, "feet": "stand"}, 260),
    ],

    # ------------------------------------------------------------------
    # MERGE — clones return in pulses; Fork grows more satisfied.
    # Three absorption bumps let the engine retire clones in groups
    # without needing a separate animation for every agent count.
    # ------------------------------------------------------------------
    "merge": [
        # Fork hears the clones returning and looks toward them.
        ({"eye": "right", "eye_dx": 1, "horn": "perk",
          "tail": "wag3", "squash": 1.02}, 180),
        # Opens up happily, hands ready, tail waving them home.
        ({"eye": "happy", "horn": "perk", "tail": "wave",
          "squash": 1.06, "body_dy": -1, "feet": "tap",
          "hands": True, "particles": "sparkle"}, 240),
        # Brace/lean into the first returning clone.
        ({"eye": "happy", "horn": "normal", "tail": "curl",
          "squash": 0.96, "lean": 1, "hands": True}, 150),
        # Absorption pulse 1: compression + energy.
        ({"eye": "blink", "horn": "droop", "tail": "pulse",
          "squash": 0.88, "lean": 1, "offset_x": 1,
          "particles": "energy"}, 150),
        # Rebound slightly larger than before.
        ({"eye": "happy", "horn": "perk", "tail": "wag2",
          "squash": 1.08, "body_dy": -1, "feet": "tap",
          "particles": "sparkle"}, 180),
        # Absorption pulse 2, a touch deeper and from the other side.
        ({"eye": "blink", "horn": "droop", "tail": "pulse",
          "squash": 0.86, "lean": -1, "offset_x": -1,
          "particles": "energy"}, 145),
        ({"eye": "happy", "horn": "perk", "tail": "wag3",
          "squash": 1.11, "body_dy": -1, "feet": "jump",
          "particles": "sparkle"}, 185),
        # Final clone: deepest squash, then all that stored energy
        # releases into a proud stretch.
        ({"eye": "narrow", "horn": "droop", "tail": "curl",
          "squash": 0.84, "lean": 1,
          "particles": "energy"}, 160),
        ({"eye": "happy", "horn": "perk", "tail": "wave",
          "squash": 1.15, "body_dy": -2, "feet": "jump",
          "particles": "sparkle"}, 230),
        # Land with weight, not a float back to neutral.
        ({"eye": "happy", "horn": "droop", "tail": "wag0",
          "squash": 0.90, "feet": "stand"}, 190),
        # Satisfied recovery and slow blink.
        ({"eye": "open", "horn": "normal", "tail": "wag1",
          "squash": 1.03, "feet": "tap",
          "particles": "sparkle"}, 220),
        ({"eye": "blink", "horn": "perk", "tail": "wave",
          "squash": 1.0, "feet": "stand"}, 340),
    ],

    # ------------------------------------------------------------------
    # SHUTDOWN — notice, wave, bow, walk away, sparkle-dissolve.
    # The walk uses alternating feet, a one-pixel bob, and tail poses
    # that lag behind the direction changes.  Squash then shrinks Fork
    # as the sparkles take over, rather than abruptly cutting him out.
    # ------------------------------------------------------------------
    "shutdown": [
        # Notice the user / realize the session is ending.
        ({"eye": "open", "eye_dx": -1, "horn": "perk",
          "tail": "wag1", "squash": 1.02}, 260),
        # Tail wave begins; happy eyes make it a goodbye, not an exit.
        ({"eye": "happy", "horn": "perk", "tail": "wave",
          "squash": 1.05, "body_dy": -1, "feet": "tap"}, 300),
        # Wink while the arrow tail keeps waving.
        ({"eye": "wink", "horn": "perk", "tail": "wave",
          "squash": 1.03, "lean": -1, "feet": "tap"}, 330),
        # Bow: lean and compress, horns droop, tail lowers politely.
        ({"eye": "blink", "horn": "droop", "tail": "droop",
          "squash": 0.90, "lean": 2, "feet": "stand"}, 380),
        # Rise from the bow with a small overshoot.
        ({"eye": "happy", "horn": "perk", "tail": "wag2",
          "squash": 1.07, "body_dy": -1, "feet": "tap",
          "particles": "sparkle"}, 230),
        # Turn toward the exit; gaze leads the body.
        ({"eye": "right", "eye_dx": 1, "horn": "normal",
          "tail": "wag1", "squash": 0.98, "lean": 1,
          "offset_x": 1, "feet": "walk1"}, 170),
        # Walk cycle: feet alternate, body bobs, tail swings behind.
        ({"eye": "right", "horn": "normal", "tail": "wag0",
          "squash": 1.0, "lean": 1, "offset_x": 3,
          "feet": "walk2"}, 150),
        ({"eye": "right", "horn": "normal", "tail": "wag2",
          "squash": 0.97, "body_dy": -1, "lean": 1,
          "offset_x": 5, "feet": "walk1"}, 150),
        ({"eye": "open", "eye_dx": 1, "horn": "normal",
          "tail": "wag3", "squash": 1.0, "lean": 1,
          "offset_x": 7, "feet": "walk2"}, 150),
        # One last glance back over the shoulder.
        ({"eye": "left", "eye_dx": -1, "horn": "perk",
          "tail": "wave", "squash": 1.02, "lean": -1,
          "offset_x": 8, "feet": "tap"}, 300),
        # Resume walking and begin shrinking into sparkles.
        ({"eye": "right", "horn": "normal", "tail": "wag2",
          "squash": 0.95, "lean": 1, "offset_x": 10,
          "feet": "walk1", "particles": "sparkle"}, 190),
        ({"eye": "happy", "horn": "droop", "tail": "wag1",
          "squash": 0.90, "body_dy": -1, "lean": 1,
          "offset_x": 12, "feet": "walk2",
          "particles": "sparkle"}, 210),
        ({"eye": "blink", "horn": "droop", "tail": "droop",
          "squash": 0.85, "lean": 1, "offset_x": 14,
          "feet": "tuck", "particles": "sparkle"}, 240),
        # Final tiny Fork, mostly memory and sparkles.
        ({"eye": "happy", "horn": "droop", "tail": "droop",
          "squash": 0.80, "body_dy": -1, "offset_x": 16,
          "feet": "tuck", "particles": "sparkle"}, 360),
    ],
}

LOOPS: set[str] = set()
