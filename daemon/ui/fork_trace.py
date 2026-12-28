"""Fork traced from Adnan's original mascot art (assets/daemon-mascot.jpg).

The parametric rig drifted from the original; this is the real Fork:
curved horns, chunky rounded body, black screen face, lavender eyes,
arrow tail. Animations transform the traced sprite in layers
(eyes / tail / whole-body squash-hop-walk) instead of redrawing him.
"""

from __future__ import annotations

TRACE = ('......DDDD...........SBBD...........', '.....PPSSD...........SSSPP..........', '....PPPPSD...........SSPPPP.........', '...SPSPSSS...........SSSPSPS........', '...DSPPPS.............SPPPSD........', '...DSPSPD.............DPSPSD........', '...DSPPSSD...........DSSPPSD........', '...DDSPPPPDP.......PDPPPPSDD........', '...DPPPPPPPPPPPPPPPPPPPPPPPD....P...', '....DPSSSPPPPPPPPPPPPPSSSPD....PPD..', '....DDPSSPPPPPPPPPPPPPSSPDD...DPPPS.', '....DPPPPPPPPPPPPPPPPPPPPPD..DDSPSDD', '....DSSPPPPPPPPPPPPPPPPPPPD..SSPPPSD', '..PDPPPPPPPPPPPPPPPPPPPPPPPD.DDSPSSD', '..PPPPPPBBBBBBBBBBBBBBBPBPPD.DDDSDDD', '..PPPSPBBBBWWBBBBBBBBWWBPPPD...DDD..', '..SPPSBBBBBWWBBBBBBBBWWBBPPPD..DDD..', 'DDPSPSBBBBBWWBBBBBBBBWWBBPPPPD.DDD..', 'PPPPPSBBBBBWWBBBBBBBBWWBBPPPSDDSSS..', 'DSPPPSBBBBBBBBBBBBBBBBBBBPPPSDDSSS..', 'SSSSPSBBBBBBBBBBBBBBBBBBBPPSSDDDSS..', 'SDPSPSBBBBBBBBBBBBBBBBBBBPPSDDDSSS..', '.SPPPPPBBBBBBBBBBBBBBBBBBPPPPDSSS...', '..PPPPPPSSSSSSSSSSSSSSSPPPPPSDSSS...', '..PBSPPPPPPPPPPPPPPPPPPPPSPPSSSDS...', '....BSPPPPPPPPPPPPPPPPPPSDPSSSDSS...', '....SBPPPPPPPPPPPPPPPPPSDDSSSSDD....', '......DPSSSPPDDDDPPSSSPPD...........', '.......DDSSPD....DPSSSPD............', '.......DDDDDD.....DDDDDD............')

_EYE_BOXES = ((11, 15), (21, 15))  # (x, y) top-left of each 2x4 eye


def _grid():
    return [list(row) for row in TRACE]


def _set_eyes(grid, kind: str, dx: int = 0) -> None:
    for ex, ey in _EYE_BOXES:
        for y in range(ey - 1, ey + 5):
            for x in range(ex - 2, ex + 4):
                if 0 <= y < len(grid) and 0 <= x < len(grid[0]) \
                        and grid[y][x] == "W":
                    grid[y][x] = "B"
        if kind == "open":
            cells = [(x, y) for x in (0, 1) for y in range(4)]
        elif kind == "blink":
            cells = [(x, 2) for x in (-1, 0, 1, 2)]
        elif kind == "happy":
            cells = [(-1, 2), (0, 1), (1, 1), (2, 2)]
        elif kind == "x":
            cells = [(-1, 0), (2, 0), (0, 1), (1, 1), (0, 2), (1, 2),
                     (-1, 3), (2, 3)]
        elif kind == "sleep":
            cells = [(-1, 1), (0, 2), (1, 2), (2, 1)]
        elif kind == "narrow":
            cells = [(x, 1) for x in (0, 1)] + [(x, 2) for x in (0, 1)]
        else:
            cells = [(x, y) for x in (0, 1) for y in range(4)]
        ch = "S" if kind in ("blink", "sleep") else "W"
        for cx, cy in cells:
            x, y = ex + cx + dx, ey + cy
            if 0 <= y < len(grid) and 0 <= x < len(grid[0]):
                grid[y][x] = ch


def _shift_tail(grid, dy: int) -> None:
    """Wag: shift tail region (x>=29) vertically."""
    if not dy:
        return
    height, width = len(grid), len(grid[0])
    tail = [[grid[y][x] for y in range(height)] for x in range(29, width)]
    for i, x in enumerate(range(29, width)):
        for y in range(height):
            src = y - dy
            grid[y][x] = tail[i][src] if 0 <= src < height else "."


def render_traced(eye: str = "open", eye_dx: int = 0, tail_dy: int = 0,
                  squash: float = 1.0, offset_x: int = 0,
                  offset_y: int = 0, lean: int = 0) -> tuple[str, ...]:
    grid = _grid()
    _set_eyes(grid, eye, eye_dx)
    _shift_tail(grid, tail_dy)
    rows = ["".join(row) for row in grid]
    if squash != 1.0:
        target = max(10, round(len(rows) * squash))
        rows = [rows[min(len(rows) - 1, int(i * len(rows) / target))]
                for i in range(target)]
        if target < len(TRACE):
            rows = ["." * len(TRACE[0])] * (len(TRACE) - target) + rows
        else:
            rows = rows[-len(TRACE):]
    if lean:
        shifted = []
        for i, row in enumerate(rows):
            amount = round(lean * (len(rows) - i) / len(rows))
            if amount > 0:
                row = "." * amount + row[:-amount]
            elif amount < 0:
                row = row[-amount:] + "." * (-amount)
            shifted.append(row)
        rows = shifted
    if offset_x or offset_y:
        width = len(TRACE[0])
        if offset_x > 0:
            rows = ["." * offset_x + row[:-offset_x] for row in rows]
        elif offset_x < 0:
            rows = [row[-offset_x:] + "." * (-offset_x) for row in rows]
        if offset_y > 0:
            rows = ["." * width] * offset_y + rows[:-offset_y]
        elif offset_y < 0:
            rows = rows[-offset_y:] + ["." * width] * (-offset_y)
    return tuple(rows)


# Animations on the traced sprite: (kwargs, duration_ms)
TRACED_ANIMATIONS = {
    "startup": [
        ({"offset_x": -24, "eye": "open"}, 90),
        ({"offset_x": -19, "offset_y": -1, "tail_dy": 1}, 90),
        ({"offset_x": -14, "tail_dy": -1}, 90),
        ({"offset_x": -10, "offset_y": -1, "tail_dy": 1}, 100),
        ({"offset_x": -6, "tail_dy": -1}, 110),
        ({"offset_x": -3, "offset_y": -1}, 120),
        ({"offset_x": -1, "squash": 0.94}, 130),
        ({"offset_x": 1, "squash": 0.92, "tail_dy": 2}, 150),
        ({"squash": 1.04, "tail_dy": -1}, 160),
        ({"eye_dx": -2, "lean": -1}, 280),
        ({"eye": "blink"}, 100),
        ({"eye_dx": 2, "lean": 1}, 280),
        ({"squash": 0.92, "eye": "happy"}, 150),
        ({"offset_y": -2, "squash": 1.05, "eye": "happy",
          "tail_dy": -2}, 220),
        ({"squash": 0.93, "eye": "happy"}, 160),
        ({"eye": "blink"}, 120),
        ({"tail_dy": 1}, 320),
    ],
    "idle": [
        ({"squash": 1.0, "tail_dy": 0}, 500),
        ({"squash": 1.02, "tail_dy": 1}, 500),
        ({"eye": "blink", "squash": 1.0}, 130),
        ({"eye_dx": -2, "tail_dy": -1}, 600),
        ({"eye_dx": 0, "squash": 0.99, "tail_dy": 0}, 500),
        ({"eye_dx": 2, "tail_dy": 1}, 600),
        ({"squash": 1.02, "tail_dy": 0}, 500),
    ],
    "success": [
        ({"squash": 0.88, "eye": "happy", "tail_dy": 2}, 180),
        ({"squash": 1.08, "offset_y": -3, "eye": "happy",
          "tail_dy": -2}, 200),
        ({"offset_y": -4, "eye": "happy", "tail_dy": -3}, 240),
        ({"offset_y": -2, "eye": "happy", "tail_dy": 1}, 160),
        ({"squash": 0.90, "eye": "blink"}, 170),
        ({"squash": 1.04, "offset_y": -1, "eye": "happy"}, 180),
        ({"eye": "happy", "tail_dy": 1}, 350),
    ],
    "error": [
        ({"offset_x": -2, "eye": "x", "tail_dy": 2}, 160),
        ({"offset_x": 1, "eye": "x", "lean": 1}, 140),
        ({"eye": "x", "lean": -1}, 300),
        ({"lean": 1, "eye": "narrow"}, 130),
        ({"lean": -1, "eye": "narrow"}, 130),
        ({"eye": "blink", "squash": 0.95}, 220),
        ({"tail_dy": 1}, 300),
    ],
    "sleeping": [
        ({"eye": "narrow", "squash": 0.97, "tail_dy": 2}, 700),
        ({"eye": "sleep", "squash": 0.94, "tail_dy": 3}, 900),
        ({"eye": "sleep", "squash": 0.96, "tail_dy": 3}, 900),
        ({"eye": "sleep", "squash": 0.94, "tail_dy": 3}, 900),
        ({"eye": "happy", "squash": 0.95, "tail_dy": 2}, 500),
        ({"eye": "sleep", "squash": 0.94, "tail_dy": 3}, 900),
    ],
    "thinking": [
        ({"eye_dx": -1, "lean": -1, "tail_dy": 1}, 450),
        ({"eye_dx": 1, "lean": 0, "tail_dy": -1}, 450),
        ({"eye_dx": 2, "lean": 1, "tail_dy": 1}, 450),
        ({"eye": "blink"}, 130),
        ({"eye": "happy", "squash": 1.03, "tail_dy": -2}, 350),
        ({"eye_dx": 0, "tail_dy": 0}, 450),
    ],
}


for _name, _seq in TRACED_ANIMATIONS.items():
    TRACED_ANIMATIONS[_name] = [
        ({**kwargs, "_traced": True}, ms) for kwargs, ms in _seq]
