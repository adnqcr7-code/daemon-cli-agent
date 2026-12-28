"""Fork animations: success, error, scared.

Choreography notes (physics first, personality second):

SUCCESS - a real jump arc, not a bounce icon. Two anticipation
frames (weight sinks, horns droop, tail curls under like a spring),
an explosive launch with vertical stretch, decelerating rise,
hang time at the apex where gravity briefly lets go (longest
duration, sparkles), accelerating fall, hard landing compression,
a smaller rebound overshoot, then a proud wink settle. Tail lags
one beat behind the body the whole way: curl on the crouch, wave
trailing at apex, wag catching up after landing.

ERROR - impact and recovery. Fork recoils backward with scared
eyes, the frame glitches twice while bold X eyes hold (the X is
the read; give it time), then a head shake whose amplitude decays
(lean -2/+2/-1/+1/0, durations shrinking), dizzy narrow eyes,
a blink, and a shake-off back to neutral. Horns perk on impact,
droop through the dizzy phase, recover last.

SCARED - the test-failure Easter egg. A startle hop (instant,
no anticipation - that's what makes it a scare), frozen tremble
with tiny alternating offsets and sweat, a suspicious peek
through narrow eyes to check if it's over, then a relief sigh:
body sinks, horns droop, slow blink, back to work.
"""

from __future__ import annotations

ANIMATIONS: dict[str, list[tuple[dict, int]]] = {
    "success": [
        # -- anticipation: sink, load the spring ----------------------
        ({"squash": 0.92, "eye": "narrow", "horn": "droop",
          "tail": "curl", "feet": "stand"}, 130),
        ({"squash": 0.82, "eye": "narrow", "horn": "droop",
          "tail": "curl", "feet": "tuck", "lean": 0}, 170),
        # -- launch: explosive stretch, tail still curled (lag) -------
        ({"squash": 1.12, "body_dy": -2, "eye": "happy",
          "horn": "perk", "tail": "curl", "feet": "jump"}, 90),
        ({"squash": 1.10, "body_dy": -3, "eye": "happy",
          "horn": "perk", "tail": "wave", "feet": "jump",
          "particles": "sparkle"}, 110),
        # -- hang time: gravity lets go, longest frame ----------------
        ({"squash": 1.02, "body_dy": -3, "eye": "happy",
          "horn": "perk", "tail": "wave", "feet": "jump",
          "particles": "sparkle"}, 240),
        # -- fall: accelerating, slight stretch, tail streams up ------
        ({"squash": 1.06, "body_dy": -2, "eye": "happy",
          "horn": "normal", "tail": "wag3", "feet": "jump"}, 90),
        ({"squash": 1.08, "body_dy": 0, "eye": "open",
          "horn": "normal", "tail": "wag3", "feet": "stand"}, 70),
        # -- landing compression --------------------------------------
        ({"squash": 0.85, "body_dy": 0, "eye": "blink",
          "horn": "droop", "tail": "wag2", "feet": "tuck",
          "particles": "sparkle"}, 150),
        # -- rebound overshoot, smaller --------------------------------
        ({"squash": 1.07, "body_dy": -1, "eye": "happy",
          "horn": "perk", "tail": "wag1", "feet": "jump"}, 120),
        ({"squash": 0.96, "body_dy": 0, "eye": "happy",
          "horn": "normal", "tail": "wag2", "feet": "stand"}, 130),
        # -- proud settle: wink at the user ----------------------------
        ({"squash": 1.0, "eye": "wink", "horn": "perk",
          "tail": "wag3", "feet": "tap"}, 340),
        ({"squash": 1.0, "eye": "happy", "horn": "normal",
          "tail": "wag1", "feet": "stand"}, 260),
    ],
    "error": [
        # -- impact: recoil, scared eyes, horns shoot up ---------------
        ({"offset_x": -2, "squash": 1.06, "eye": "scared",
          "horn": "perk", "tail": "droop", "feet": "jump",
          "particles": "sweat"}, 140),
        # -- glitch + bold X hold (the X is the read, give it time) ----
        ({"offset_x": -1, "eye": "x", "horn": "perk",
          "tail": "droop", "glitch": True}, 110),
        ({"offset_x": 0, "eye": "x", "horn": "droop",
          "tail": "droop", "glitch": True,
          "particles": "sweat"}, 110),
        ({"eye": "x", "horn": "droop", "tail": "droop",
          "squash": 0.94}, 300),
        # -- head shake, amplitude decaying ----------------------------
        ({"lean": -2, "eye": "x", "horn": "droop",
          "tail": "wag0"}, 110),
        ({"lean": 2, "eye": "blink", "horn": "droop",
          "tail": "wag0"}, 110),
        ({"lean": -1, "eye": "narrow", "horn": "droop",
          "tail": "droop"}, 120),
        ({"lean": 1, "eye": "narrow", "horn": "droop",
          "tail": "droop"}, 120),
        # -- dizzy ------------------------------------------------------
        ({"lean": 0, "eye": "narrow", "eye_dx": -1,
          "squash": 0.95, "horn": "droop", "tail": "droop"}, 200),
        ({"eye": "narrow", "eye_dx": 1, "squash": 0.96,
          "horn": "droop", "tail": "curl"}, 200),
        # -- recovery: blink, shake-off, horns recover last ------------
        ({"eye": "blink", "squash": 0.98, "horn": "droop",
          "tail": "curl"}, 160),
        ({"eye": "open", "squash": 1.03, "horn": "normal",
          "tail": "wag2", "feet": "tap"}, 150),
        ({"eye": "open", "squash": 1.0, "horn": "normal",
          "tail": "wag1", "feet": "stand"}, 280),
    ],
    "scared": [
        # -- startle hop: NO anticipation, that's the scare ------------
        ({"body_dy": -3, "squash": 1.12, "eye": "scared",
          "horn": "perk", "tail": "droop", "feet": "jump",
          "particles": "sweat"}, 120),
        ({"body_dy": -1, "squash": 1.05, "eye": "scared",
          "horn": "perk", "tail": "droop", "feet": "jump"}, 90),
        # -- land frozen, trembling -------------------------------------
        ({"squash": 0.90, "eye": "scared", "horn": "perk",
          "tail": "curl", "feet": "tuck",
          "particles": "sweat"}, 160),
        ({"offset_x": 1, "squash": 0.91, "eye": "scared",
          "horn": "perk", "tail": "curl", "feet": "tuck"}, 80),
        ({"offset_x": -1, "squash": 0.90, "eye": "scared",
          "horn": "perk", "tail": "curl", "feet": "tuck",
          "particles": "sweat"}, 80),
        ({"offset_x": 1, "squash": 0.91, "eye": "scared",
          "horn": "normal", "tail": "curl", "feet": "tuck"}, 90),
        ({"offset_x": 0, "squash": 0.92, "eye": "scared",
          "horn": "normal", "tail": "curl", "feet": "tuck"}, 220),
        # -- peek: is it over? -------------------------------------------
        ({"eye": "narrow", "eye_dx": 2, "lean": 1,
          "squash": 0.94, "horn": "normal", "tail": "curl",
          "feet": "stand"}, 260),
        ({"eye": "narrow", "eye_dx": -2, "lean": -1,
          "squash": 0.94, "horn": "normal", "tail": "curl",
          "feet": "stand"}, 260),
        # -- relief sigh: sink, droop, slow blink ------------------------
        ({"eye": "blink", "squash": 0.88, "horn": "droop",
          "tail": "droop", "feet": "stand"}, 300),
        ({"eye": "open", "squash": 0.97, "horn": "droop",
          "tail": "wag0", "feet": "stand"}, 220),
        ({"eye": "open", "squash": 1.0, "horn": "normal",
          "tail": "wag1", "feet": "stand"}, 260),
    ],
}

LOOPS: set[str] = set()
