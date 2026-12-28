"""Fork sleep / wake / idle animations.

Personality notes:
- Sleeping Fork is the beloved pose: body lowered, tail resting on
  the ground (droop -> curl), slow breathing, floating zzz. One
  horn twitches mid-dream; briefly his eyes go happy — good dream.
- Waking is a full-body event: stir, crack eyes, huge stretch,
  yawn, shake it off, alert.
- Idle is alive but never distracting: breathing, a blink, glances
  that lead with the eyes and follow with the lean, a weight shift,
  one foot tap, tail pendulum swinging through every wag state.
- install_sleep (Easter egg): Fork fights to stay awake through a
  dependency install. Head nods deeper each cycle, startles awake,
  loses the fight slower and slower, finally sleeps.
"""

from __future__ import annotations

ANIMATIONS: dict[str, list[tuple[dict, int]]] = {
    # ---------------------------------------------------------- sleeping
    # Long gentle cycle (~9s): settle in, breathe, twitch, dream.
    "sleeping": [
        # eyelids get heavy
        ({"eye": "narrow", "squash": 0.98, "horn": "droop",
          "tail": "wag1"}, 700),
        ({"eye": "blink", "squash": 0.96, "horn": "droop",
          "tail": "droop"}, 700),
        # body lowers, tail comes to rest on the ground
        ({"eye": "sleep", "squash": 0.93, "horn": "droop",
          "feet": "tuck", "tail": "droop"}, 800),
        ({"eye": "sleep", "squash": 0.90, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 900),
        # slow breathing: inhale rises, exhale settles lower
        ({"eye": "sleep", "squash": 0.93, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 1100),
        ({"eye": "sleep", "squash": 0.90, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 1100),
        # horn twitch — dreaming about something
        ({"eye": "sleep", "squash": 0.91, "horn": "perk",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 180),
        ({"eye": "sleep", "squash": 0.90, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 900),
        # good dream: happy eyes, tiny tail-tip wag in his sleep
        ({"eye": "happy", "squash": 0.92, "horn": "droop",
          "feet": "tuck", "tail": "wag2", "particles": "zzz"}, 700),
        ({"eye": "sleep", "squash": 0.90, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 1100),
        ({"eye": "sleep", "squash": 0.93, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 1100),
    ],
    # ------------------------------------------------------------ waking
    "waking": [
        # stir: still asleep, one breath catches
        ({"eye": "sleep", "squash": 0.90, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 350),
        ({"eye": "sleep", "squash": 0.94, "lean": 1, "horn": "droop",
          "feet": "tuck", "tail": "droop"}, 260),
        # eyes crack open, unimpressed
        ({"eye": "narrow", "squash": 0.96, "horn": "droop",
          "tail": "droop"}, 320),
        ({"eye": "blink", "squash": 0.98, "horn": "normal",
          "tail": "wag1"}, 200),
        # the big stretch: full height, horns perk, tail waves
        ({"eye": "happy", "squash": 1.15, "body_dy": -1,
          "horn": "perk", "feet": "tuck", "tail": "wave"}, 420),
        ({"eye": "happy", "squash": 1.10, "horn": "perk",
          "tail": "wave"}, 260),
        # yawn: eyes squeeze shut, body deflates
        ({"eye": "sleep", "squash": 1.02, "horn": "droop",
          "particles": "zzz", "tail": "droop"}, 380),
        # shake it off, left-right-left, tail lags behind
        ({"eye": "blink", "lean": -1, "squash": 0.98,
          "tail": "wag3"}, 130),
        ({"eye": "open", "lean": 1, "squash": 1.0,
          "tail": "wag0"}, 130),
        ({"eye": "open", "lean": -1, "squash": 1.0,
          "horn": "perk", "tail": "wag2"}, 130),
        # alert and ready, little sparkle of determination
        ({"eye": "open", "lean": 0, "squash": 1.03, "horn": "perk",
          "particles": "sparkle", "tail": "wag2"}, 300),
        ({"eye": "happy", "squash": 1.0, "tail": "wag1"}, 320),
    ],
    # -------------------------------------------------------------- idle
    # Seamless loop: breathe, blink, glance, shift, tap, pendulum tail.
    "idle": [
        ({"eye": "open", "squash": 1.0, "tail": "wag1"}, 460),
        ({"eye": "open", "squash": 1.03, "tail": "wag2"}, 460),
        ({"eye": "blink", "squash": 1.0, "tail": "wag3"}, 150),
        ({"eye": "open", "squash": 0.98, "tail": "wag2"}, 460),
        # glance left: eyes lead, lean follows a frame later
        ({"eye": "left", "eye_dx": -1, "squash": 1.0,
          "tail": "wag1"}, 420),
        ({"eye": "left", "eye_dx": -2, "lean": -1, "squash": 1.01,
          "horn": "perk", "tail": "wag0"}, 520),
        ({"eye": "blink", "lean": -1, "squash": 1.0,
          "tail": "wag1"}, 150),
        # weight shift to the other foot
        ({"eye": "open", "lean": 1, "squash": 0.99,
          "feet": "tap", "tail": "wag2"}, 380),
        ({"eye": "right", "eye_dx": 1, "lean": 1, "squash": 1.02,
          "tail": "wag3"}, 460),
        ({"eye": "open", "lean": 0, "squash": 1.0,
          "feet": "stand", "tail": "wag2"}, 460),
        ({"eye": "open", "squash": 0.98, "tail": "wag1"}, 460),
    ],
    # ----------------------------------------------------- install_sleep
    # Easter egg: fighting sleep during a long dependency install.
    "install_sleep": [
        # watching the progress bar, determined
        ({"eye": "open", "squash": 1.02, "horn": "perk",
          "tail": "wag2"}, 700),
        ({"eye": "narrow", "squash": 1.0, "tail": "wag1"}, 700),
        # first nod: head dips, catches himself
        ({"eye": "blink", "lean": 1, "squash": 0.97,
          "horn": "droop", "tail": "droop"}, 420),
        ({"eye": "open", "lean": 0, "squash": 1.04,
          "horn": "perk", "tail": "wag3"}, 300),
        # second nod, deeper and longer
        ({"eye": "narrow", "lean": 1, "squash": 0.95,
          "horn": "droop", "tail": "droop"}, 650),
        ({"eye": "sleep", "lean": 1, "squash": 0.93,
          "horn": "droop", "feet": "tuck", "tail": "curl"}, 800),
        # startle awake! still installing?
        ({"eye": "scared", "lean": 0, "squash": 1.08,
          "body_dy": -1, "horn": "perk", "tail": "wave"}, 260),
        ({"eye": "open", "squash": 1.02, "horn": "perk",
          "tail": "wag2"}, 600),
        # losing the fight, slower this time
        ({"eye": "narrow", "squash": 0.98, "horn": "droop",
          "tail": "wag1"}, 900),
        ({"eye": "blink", "lean": -1, "squash": 0.95,
          "horn": "droop", "tail": "droop"}, 900),
        ({"eye": "sleep", "lean": -1, "squash": 0.92,
          "horn": "droop", "feet": "tuck", "tail": "curl",
          "particles": "zzz"}, 1100),
        # gone. tail resting on the ground, breathing slow
        ({"eye": "sleep", "squash": 0.90, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 1200),
        ({"eye": "sleep", "squash": 0.93, "horn": "droop",
          "feet": "tuck", "tail": "curl", "particles": "zzz"}, 1200),
    ],
}

LOOPS = {"sleeping", "idle", "install_sleep"}
