"""Fork, the DAEMON mascot: pixel frames and animations.

Fork is the purple pixel daemon (horns, tail, black screen face).
This module owns his small welcome-screen form and every animation
frame: walk-in, blink, tail-wag thinking, sub-agent clones,
celebration, and sleep. Rendering to Rich Text lives here too so
render.py only places the frames.
"""

from __future__ import annotations

from rich.text import Text

PALETTE = {
    "P": "#8b5cf6", "S": "#5b21b6", "D": "#2e1054",
    "B": "#0c0c10", "W": "#ede9fe",
}

# Full-size Fork (assets/daemon-mascot.jpg), palette chars per pixel.
FULL_ROWS = (
    ".....DDDDD..........DDSP..........",
    ".....DDDDD..........DSSDP.........",
    "....DDSSDD..........DSSDD.........",
    "...DDSPDD...........SSPPDD........",
    "...DPPSD.............DSPPD........",
    "...DPPSDD...........DDSPPD........",
    "...DSPPPDS.........DDPPPPD........",
    "...DDSPPSDD.......DDSPPSDD........",
    "....DSSSPPDDDDDDDDDSPSSSDD....DS..",
    "....SDSSPPPPPPPPPPPPPSSDD....DSD..",
    "....SSSPPPPPPPPPPPPPPPPPP....DPSD.",
    "....DSPPPPPPPPPPPPPPPPPPD...DPPPSD",
    "...DDPPPPPPPPPPPPPPPPPPPDD.PDSPSSD",
    "..SDPPPBBBBBBBBBBBBBBBSPPDS.PDSSSS",
    "..SSPPDBBBBBBBBBBBBBBBDSPSD..SSSS.",
    "..DSPDBBBBBBBBBBBBSSBBBDPDDD.SSD..",
    "DDDSPDBBBPWBBBBBBBWWBBBDPPDD.SDD..",
    "DDPPPDBBBPWBBBBBBBWWBBBDPPPDPPSS..",
    "DSPPPDBBBPWBBBBBBBWWBBBDPPPDPPSS..",
    "DDSSPDBBBDDBBBBBBBDDBBBDPSSDDDSS..",
    "DDDSPPDBBBBBBBBBBBBBBBDSPSDDPSSS..",
    ".DDSPPPDDDDDDDDDDDDDDDSPPSDPDSD...",
    "..SDPPPPPPPPPPPPPPPPPPPPSDDDSSD...",
    "...DDPPPPPPPPPPPPPPPPPPPDDSDSD....",
    "....DDPPPPPPPPPPPPPPPPPDDSDDDS....",
    ".....DDDSSSDDDDDDDSSSDPP..........",
    "......DDSSDDDDDDDDSSDDD...........",
    "......DDDDDD.....DDDDD............",
)


def _downsample(rows, width: int) -> tuple[str, ...]:
    """Nearest-sample pixel rows to a smaller width, keeping aspect."""
    src_h, src_w = len(rows), len(rows[0])
    height = max(2, round(src_h * width / src_w))
    out = []
    for y in range(height):
        sy = min(src_h - 1, int((y + 0.5) * src_h / height))
        line = ""
        for x in range(width):
            sx = min(src_w - 1, int((x + 0.5) * src_w / width))
            line += rows[sy][sx]
        out.append(line)
    return tuple(out)


# Welcome Fork: ~60% smaller than the original banner form.
# Hand-drawn at small size so the screen face + eyes survive.
SMALL_ROWS = (
    ".DD..........DD...",
    ".DSD........DSD...",
    ".DPPD......DPPD...",
    "..DPPDDDDDDPPD....",
    ".DPPPPPPPPPPPPD.D.",
    "DPPBBBBBBBBBBPPDPD",
    "DPBBWBBBBBWBBPDSD.",
    "DPBBBBBBBBBBPPSD..",
    ".DPPPPPPPPPPPDSD..",
    "..DDPPPPPPPPDD....",
    "...DSD....DSD.....",
)
# Clone Forks for sub-agents.
TINY_ROWS = (
    "D.D....D",
    "DPDDDDPD",
    "PBBBBBBP",
    "PBWBBWBP",
    "PPPPPPPD",
    ".D....D.",
)


def _blink(rows) -> tuple[str, ...]:
    """Eyes closed: white eye pixels become face-black."""
    return tuple(row.replace("W", "B") for row in rows)


def _tail_wag(rows, phase: int) -> tuple[str, ...]:
    """Shift the tail (rightmost columns) up/down by phase."""
    if phase == 0:
        return rows
    grid = [list(row) for row in rows]
    height, width = len(grid), len(grid[0])
    tail_cols = range(max(0, width - 4), width)
    column = [[grid[y][x] for y in range(height)] for x in tail_cols]
    for i, x in enumerate(tail_cols):
        for y in range(height):
            src = y - phase
            grid[y][x] = column[i][src] if 0 <= src < height else "."
    return tuple("".join(row) for row in grid)


def text_lines(rows, *, offset: int = 0) -> list[Text]:
    """Pixel rows -> half-block Rich lines (2 pixel rows per line)."""
    rows = list(rows)
    if len(rows) % 2:
        rows.append("." * len(rows[0]))
    lines: list[Text] = []
    for index in range(0, len(rows), 2):
        top, bottom = rows[index], rows[index + 1]
        line = Text(" " * offset)
        for upper, lower in zip(top, bottom):
            if upper == "." and lower == ".":
                line.append(" ")
            elif lower == ".":
                line.append("▀", style=PALETTE[upper])
            elif upper == ".":
                line.append("▄", style=PALETTE[lower])
            else:
                line.append("▀", style=f"{PALETTE[upper]} on {PALETTE[lower]}")
        lines.append(line)
    return lines


def walk_frames(steps: int = 6) -> list[tuple[str, ...]]:
    """Fork walks in from the left with a little bob, then blinks."""
    frames = []
    for step in range(steps):
        offset = step * 2
        rows = tuple(" " * 0 + row for row in SMALL_ROWS)
        padded = tuple((" " * offset + row).replace(" ", ".")
                       for row in rows)
        if step % 2:  # bob: one pixel-row up
            padded = padded[1:] + ("." * len(padded[0]),)
        frames.append(padded)
    frames.append(SMALL_ROWS)            # stops beside the logo
    frames.append(_blink(SMALL_ROWS))    # blink
    frames.append(SMALL_ROWS)
    frames.append(_blink(SMALL_ROWS))    # blink again
    frames.append(SMALL_ROWS)
    return frames


def thinking_frame(phase: int) -> Text:
    """Tail-wag loading line: mini Fork + wagging tail + label."""
    wag = ("~", "≈", "~", "∿")[phase % 4]
    dots = "." * (phase % 3 + 1)
    line = Text("  ")
    line.append("▟█▙", style=PALETTE["P"])
    line.append(wag, style=PALETTE["S"])
    line.append(f" thinking{dots}", style="grey58")
    return line


def celebration_lines() -> list[Text]:
    """Tiny celebration: Fork hops with pixel stars."""
    lines = []
    stars = Text("  ✦   ✧   ✦", style="#facc15")
    lines.append(stars)
    lines.extend(text_lines(SMALL_ROWS, offset=2))
    return lines


def sleep_lines(phase: int = 0) -> list[Text]:
    """Fork asleep, floating z Z pixels."""
    lines = text_lines(_blink(SMALL_ROWS), offset=2)
    zzz = ("  z", "   z Z", "    Z z Z")[phase % 3]
    lines.insert(0, Text(zzz, style="grey58"))
    return lines


def clone_lines(count: int = 3, label: str = "") -> list[Text]:
    """Little Fork clones side by side when sub-agents spawn."""
    clones = [text_lines(TINY_ROWS) for _ in range(max(1, count))]
    lines: list[Text] = []
    for index in range(len(clones[0])):
        line = Text("  ")
        for clone in clones:
            line.append_text(clone[index])
            line.append("  ")
        lines.append(line)
    if label:
        lines.append(Text(f"  {label}", style="grey58"))
    return lines


# Tiny Fork beside the input box (two-line prompt).
PROMPT_FORK = "▛ ▟\n▙█▟ › "
