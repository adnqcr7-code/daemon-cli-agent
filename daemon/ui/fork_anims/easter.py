"""Fork easter eggs: rare personality animations.

bug_eat       after debugging — spots a bug, tracks it, pounces, eats it
pocket_file   missing file — searches, remembers, pulls it from his pocket
typing_watch  occasionally watches what you're typing
dance/sneeze/coffee/wink_heart — physics-polished extras
"""

from __future__ import annotations


def _f(ms: int, **pose) -> tuple[dict, int]:
    return (pose, ms)


ANIMATIONS: dict[str, list[tuple[dict, int]]] = {
    # ------------------------------------------------------------ bug_eat
    # Notice -> track the bug's hops with eyes only -> anticipation
    # crouch (tail stills, horns droop) -> pounce arc -> catch squash
    # -> chew pulses -> swallow stretch -> proud burp sparkle.
    "bug_eat": [
        _f(220, eye="open", tail="wag1"),
        _f(180, eye="right", eye_dx=2, particles="bug", horn="perk",
           tail="wag2"),
        _f(160, eye="right", eye_dx=3, particles="bug", lean=1,
           tail="wag3"),
        _f(160, eye="left", eye_dx=-2, particles="bug", lean=-1,
           tail="wag0"),                       # bug hops the other way
        _f(200, eye="narrow", eye_dx=2, particles="bug", squash=0.92,
           horn="droop", tail="curl"),         # lock on, crouch
        _f(140, eye="narrow", eye_dx=3, particles="bug", squash=0.84,
           lean=1, horn="droop", tail="curl", feet="tuck"),
        _f(110, eye="scared", body_dy=-3, squash=1.12, lean=3,
           offset_x=2, feet="jump", tail="wag3", horn="perk"),  # pounce
        _f(90, eye="happy", body_dy=-1, squash=1.05, lean=2,
           offset_x=3, feet="jump", tail="wave"),
        _f(160, eye="happy", squash=0.82, lean=1, offset_x=3,
           particles="sparkle", tail="wag2"),  # catch! landing squash
        _f(150, eye="happy", squash=0.94, offset_x=3, tail="wag1"),
        _f(150, eye="blink", squash=0.86, offset_x=3, tail="wag2"),  # chew
        _f(150, eye="happy", squash=0.95, offset_x=3, tail="wag1"),
        _f(160, eye="blink", squash=0.87, offset_x=3, tail="wag2"),  # chew
        _f(200, eye="happy", squash=1.1, body_dy=-1, offset_x=3,
           horn="perk", tail="heart"),         # swallow stretch
        _f(320, eye="wink", squash=1.0, offset_x=3, particles="sparkle",
           tail="wave", feet="tap"),           # proud burp
        _f(260, eye="open", offset_x=3, tail="wag1"),
    ],
    # --------------------------------------------------------- pocket_file
    # Where is it? scan -> panic sweat -> idea perk -> reach into the
    # pocket (deep lean + squash, hands) -> rummage -> pull file out
    # with overshoot -> present it proudly.
    "pocket_file": [
        _f(200, eye="question", particles="question", tail="wag1"),
        _f(170, eye="left", eye_dx=-3, lean=-1, tail="wag0"),
        _f(170, eye="right", eye_dx=3, lean=1, tail="wag3"),
        _f(200, eye="scared", particles="sweat", squash=0.94,
           horn="droop", tail="droop"),
        _f(240, eye="up", horn="perk", particles="sparkle",
           squash=1.08, tail="pulse"),         # idea!
        _f(180, eye="right", eye_dx=2, lean=2, squash=0.92,
           hands=True, tail="wag2"),
        _f(160, eye="narrow", eye_dx=3, lean=3, squash=0.85,
           hands=True, tail="curl"),           # reach deep
        _f(140, eye="narrow", lean=2, squash=0.88, hands=True,
           tail="wag1"),                       # rummage
        _f(140, eye="narrow", lean=3, squash=0.84, hands=True,
           tail="wag3"),                       # rummage harder
        _f(130, eye="scared", lean=1, squash=1.12, body_dy=-2,
           hands=True, particles="file", horn="perk",
           tail="wave"),                       # yank it out, overshoot
        _f(180, eye="happy", squash=0.9, particles="file",
           hands=True, tail="wag2"),           # landing
        _f(340, eye="happy", squash=1.04, particles="file",
           hands=True, horn="perk", tail="heart", feet="tap"),
        _f(280, eye="wink", particles="sparkle", tail="wave"),
    ],
    # --------------------------------------------------------- typing_watch
    # Eyes drop to your keyboard, track the typing left->right in
    # little steps, glance up at you (caught!), blink, back down,
    # tiny approving nod.
    "typing_watch": [
        _f(260, eye="open", tail="wag1"),
        _f(200, eye="left", eye_dx=-3, lean=-1, squash=0.97,
           tail="curl"),                       # looks down-left
        _f(150, eye="left", eye_dx=-2, lean=-1, tail="curl"),
        _f(150, eye="open", eye_dx=-1, tail="curl"),
        _f(150, eye="open", eye_dx=0, tail="curl"),
        _f(150, eye="right", eye_dx=1, lean=1, tail="curl"),
        _f(150, eye="right", eye_dx=2, lean=1, tail="curl"),
        _f(220, eye="right", eye_dx=3, lean=1, horn="perk",
           tail="wag2"),                       # interesting line!
        _f(180, eye="scared", horn="perk", squash=1.06,
           tail="wag3"),                       # caught looking
        _f(140, eye="blink", tail="wag1"),
        _f(200, eye="open", tail="wag1"),      # innocent face
        _f(240, eye="left", eye_dx=-2, lean=-1, squash=0.97,
           tail="curl"),                       # ...back to watching
        _f(200, eye="happy", squash=0.94, tail="heart"),  # nod
        _f(240, eye="happy", squash=1.02, tail="wave"),
    ],
    # --------------------------------------------------------------- dance
    # Bounce rhythm: squash on the beat, stretch off it, lean swaps,
    # feet tap alternate, tail waves in counter-rhythm.
    "dance": [
        _f(160, eye="happy", squash=0.86, lean=-2, feet="tap",
           tail="wave", particles="sparkle"),
        _f(140, eye="happy", squash=1.12, body_dy=-2, lean=-1,
           feet="jump", tail="wag3"),
        _f(160, eye="wink", squash=0.86, lean=2, feet="stand",
           tail="wave"),
        _f(140, eye="happy", squash=1.12, body_dy=-2, lean=1,
           feet="jump", tail="wag0", particles="sparkle"),
        _f(160, eye="happy", squash=0.84, lean=-2, feet="tap",
           tail="heart"),
        _f(140, eye="love", squash=1.14, body_dy=-3, lean=0,
           feet="jump", tail="wave", horn="perk"),
        _f(180, eye="happy", squash=0.88, lean=2, feet="tap",
           tail="wag2", particles="sparkle"),
        _f(220, eye="happy", squash=1.0, tail="wave", horn="perk"),
    ],
    # -------------------------------------------------------------- sneeze
    # Inhale stretch builds, tremble hold, explosive forward lean,
    # recoil, sniffle recovery.
    "sneeze": [
        _f(200, eye="open", tail="wag1"),
        _f(220, eye="narrow", squash=1.06, lean=-1, horn="droop",
           tail="curl"),                       # inhale...
        _f(200, eye="blink", squash=1.12, lean=-2, horn="droop",
           tail="curl"),
        _f(120, eye="blink", squash=1.13, lean=-1, tail="curl"),  # tremble
        _f(120, eye="blink", squash=1.12, lean=-2, tail="curl"),
        _f(90, eye="scared", squash=0.82, lean=4, body_dy=1,
           particles="sparkle", tail="wag3", feet="tuck"),  # ACHOO
        _f(160, eye="x", squash=0.9, lean=2, tail="droop",
           particles="sweat"),
        _f(220, eye="blink", squash=0.96, lean=-1, horn="droop",
           tail="droop"),                      # sniffle
        _f(260, eye="open", squash=1.0, tail="wag1"),
        _f(240, eye="wink", tail="wave"),      # excuse me
    ],
    # -------------------------------------------------------------- coffee
    # Sleepy droop, sip lean, energy hits: perk + jitter, tail pulse,
    # wide awake bounce.
    "coffee": [
        _f(280, eye="sleep", squash=0.94, horn="droop", tail="droop",
           particles="zzz"),
        _f(240, eye="blink", squash=0.95, lean=1, hands=True,
           tail="droop"),
        _f(300, eye="blink", squash=0.97, lean=2, hands=True,
           tail="curl"),                       # sip
        _f(200, eye="open", squash=1.05, horn="perk", tail="pulse",
           particles="energy"),
        _f(110, eye="scared", squash=1.1, lean=-1, tail="pulse",
           particles="energy", feet="tap"),    # jitter
        _f(110, eye="scared", squash=1.08, lean=1, tail="pulse",
           particles="energy"),
        _f(130, eye="happy", squash=1.12, body_dy=-2, feet="jump",
           tail="wave", particles="sparkle"),
        _f(200, eye="happy", squash=0.92, tail="wag2"),
        _f(300, eye="open", squash=1.02, horn="perk", tail="wag1",
           feet="tap"),                        # awake now
    ],
    # ---------------------------------------------------------- wink_heart
    "wink_heart": [
        _f(220, eye="open", tail="wag1"),
        _f(200, eye="wink", lean=1, tail="heart", horn="perk"),
        _f(180, eye="love", squash=0.9, tail="heart"),
        _f(150, eye="love", squash=1.12, body_dy=-2, feet="jump",
           tail="heart", particles="sparkle"),
        _f(180, eye="happy", squash=0.9, tail="heart"),
        _f(260, eye="wink", lean=-1, tail="wave"),
        _f(240, eye="open", tail="wag1"),
    ],
}

LOOPS: set[str] = set()
