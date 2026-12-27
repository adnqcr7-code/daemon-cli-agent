"""Fork animation engine: differential stage + priority animator.

The sprite/animation definitions live in ``fork_sprites`` (poses,
``ANIMATIONS``, ``LOOPS``, ``IDLE_VARIANTS``); this module owns
*playback*: a fixed-height terminal region redrawn differentially,
a single worker thread, priority-based interruption, idle behaviour,
reduced-motion / non-TTY fallbacks, sub-agent clone rows, and a
render benchmark.

Design notes
------------
- One worker thread owns the stage. ``play()`` never blocks; it
  posts a request and interrupts the current frame wait through a
  condition variable, so higher/equal priority animations preempt
  immediately (no waiting out a long frame).
- Frame durations come from the animation data (milliseconds) and
  are divided by ``speed``; playback is capped at 24 FPS.
- The stage only rewrites lines whose serialized form changed,
  using cursor-up + erase-line, so a mostly-static Fork costs a
  few bytes per frame and never scrolls the terminal.
- Reduced motion (``DAEMON_REDUCED_MOTION`` / ``DAEMON_NO_ANIM``)
  and non-TTY output draw a single representative frame and never
  start a thread or emit cursor tricks.
"""

from __future__ import annotations

import os
import random
import threading
import time
from typing import Any, Iterable, Optional

from rich.style import Style
from rich.text import Text

from . import fork as _fork

try:  # sprite definitions are provided by fork_sprites
    from . import fork_sprites as _sprites
except Exception:  # pragma: no cover - exercised only pre-integration
    _sprites = None

# Test/override hooks: when set (not None / non-empty) these win over
# fork_sprites, which lets tests inject tiny fake animations.
ANIMATIONS: Optional[dict] = None
LOOPS: Optional[set] = None
IDLE_VARIANTS: Optional[list] = None

MAX_FPS = 24.0
#: Animations that lower-priority requests may not interrupt.
NON_INTERRUPTIBLE = frozenset({"startup", "success", "error", "shutdown",
                               "wake", "spawn", "merge"})
MAX_CLONES_SHOWN = 6


def _animations() -> dict:
    if ANIMATIONS is not None:
        return ANIMATIONS
    merged = dict(getattr(_sprites, "ANIMATIONS", {}) or {})
    try:
        from .fork_trace import TRACED_ANIMATIONS
        merged.update(TRACED_ANIMATIONS)  # traced Fork wins main states
    except Exception:  # pragma: no cover
        pass
    return merged


def _loops() -> set:
    if LOOPS is not None:
        return set(LOOPS)
    return set(getattr(_sprites, "LOOPS", set()) or set())


def _idle_variants() -> list:
    if IDLE_VARIANTS is not None:
        return list(IDLE_VARIANTS)
    return list(getattr(_sprites, "IDLE_VARIANTS", []) or [])


#: Extended palette: fork.PALETTE plus sprite particle colours.
PALETTE = {**_fork.PALETTE, "Y": "#facc15", "C": "#22d3ee"}


def rows_to_lines(rows) -> list[Text]:
    """Pixel rows -> half-block lines, full sprite palette."""
    rows = list(rows)
    if rows and len(rows) % 2:
        rows.append("." * len(rows[0]))
    lines: list[Text] = []
    for index in range(0, len(rows), 2):
        top, bottom = rows[index], rows[index + 1]
        line = Text()
        for upper, lower in zip(top, bottom):
            if upper == "." and lower == ".":
                line.append(" ")
            elif lower == ".":
                line.append("▀", style=PALETTE.get(upper, "#8b5cf6"))
            elif upper == ".":
                line.append("▄", style=PALETTE.get(lower, "#8b5cf6"))
            else:
                line.append(
                    "▀",
                    style=f"{PALETTE.get(upper, '#8b5cf6')} "
                          f"on {PALETTE.get(lower, '#8b5cf6')}")
        lines.append(line)
    return lines


def render_pose(pose: Any) -> tuple[str, ...]:
    """Pose dict/dataclass -> pixel rows, via fork_sprites if present."""
    if isinstance(pose, dict) and pose.get("_traced"):
        from .fork_trace import render_traced
        return render_traced(
            **{k: v for k, v in pose.items() if k != "_traced"})
    if _sprites is not None and hasattr(_sprites, "render_fork"):
        if isinstance(pose, dict):
            import dataclasses
            fields = {f.name for f in dataclasses.fields(_sprites.ForkPose)}
            pose_obj = _sprites.ForkPose(
                **{k: v for k, v in pose.items() if k in fields})
        else:
            pose_obj = pose
        return tuple(_sprites.render_fork(pose_obj))
    # Fallback until fork_sprites lands: small Fork, blink if asked.
    rows = _fork.SMALL_ROWS
    eyes = pose.get("eyes") if isinstance(pose, dict) else getattr(
        pose, "eyes", None)
    if eyes in ("closed", "blink", "sleep"):
        rows = tuple(row.replace("W", "B") for row in rows)
    return rows


def _serialize(line: Text) -> str:
    """Rich Text -> ANSI string (true-colour via Style.render)."""
    plain = line.plain
    if not line.spans:
        return plain
    out: list[str] = []
    cursor = 0
    for span in sorted(line.spans, key=lambda s: s.start):
        if span.start > cursor:
            out.append(plain[cursor:span.start])
        segment = plain[span.start:span.end]
        try:
            out.append(Style.parse(str(span.style)).render(segment))
        except Exception:
            out.append(segment)
        cursor = max(cursor, span.end)
    if cursor < len(plain):
        out.append(plain[cursor:])
    return "".join(out)


class ForkStage:
    """Fixed-height terminal region with differential rendering.

    First ``draw`` prints the whole region (reserving ``height``
    lines, cursor ends below it). Later draws move up and rewrite
    only changed lines. ``clear`` erases the region and leaves the
    cursor at its top. Non-TTY: the first draw prints once as a
    static fallback and later draws are no-ops.
    """

    def __init__(self, console, height: int) -> None:
        self.console = console
        self.height = max(1, int(height))
        self._lock = threading.RLock()
        self._previous: Optional[list[str]] = None
        self._static_printed = False

    # ------------------------------------------------------------- tty
    @property
    def is_tty(self) -> bool:
        is_terminal = getattr(self.console, "is_terminal", None)
        if is_terminal is not None:
            return bool(is_terminal)
        stream = getattr(self.console, "file", None)
        isatty = getattr(stream, "isatty", None)
        return bool(isatty()) if callable(isatty) else False

    @property
    def _stream(self):
        return getattr(self.console, "file", None)

    def _write(self, data: str) -> None:
        stream = self._stream
        if stream is None:
            print(data, end="")
            return
        stream.write(data)
        stream.flush()

    def hide_cursor(self) -> None:
        if self.is_tty:
            with self._lock:
                self._write("\x1b[?25l")

    def show_cursor(self) -> None:
        if self.is_tty:
            with self._lock:
                self._write("\x1b[?25h")

    # ------------------------------------------------------------ draw
    def _normalize(self, lines: Iterable[Text]) -> list[str]:
        serialized = [_serialize(line) for line in lines]
        serialized = serialized[: self.height]
        serialized += [""] * (self.height - len(serialized))
        return serialized

    def draw(self, lines: list[Text]) -> None:
        with self._lock:
            current = self._normalize(lines)
            if not self.is_tty:
                if not self._static_printed:
                    self._static_printed = True
                    self._previous = current
                    for line in lines:
                        self._write(line.plain.rstrip() + "\n")
                return
            if self._previous is None:
                # Reserve the region.
                for line in current:
                    self._write("\r\x1b[2K" + line + "\r\n")
                self._previous = current
                return
            if current == self._previous:
                return
            out = [f"\x1b[{self.height}A"]
            for index, (new, old) in enumerate(
                    zip(current, self._previous)):
                if new != old:
                    out.append("\r\x1b[2K" + new)
                if index < self.height - 1:
                    out.append("\x1b[1B")
                else:
                    out.append("\r\n")
            self._write("".join(out))
            self._previous = current

    def clear(self) -> None:
        with self._lock:
            if not self.is_tty or self._previous is None:
                self._previous = None
                return
            out = [f"\x1b[{self.height}A"]
            for index in range(self.height):
                out.append("\r\x1b[2K")
                if index < self.height - 1:
                    out.append("\x1b[1B")
            if self.height > 1:
                out.append(f"\x1b[{self.height - 1}A")
            out.append("\r")
            self._write("".join(out))
            self._previous = None

    def reset(self) -> None:
        """Forget the region (cursor is below it); next draw is fresh."""
        with self._lock:
            self._previous = None
            self._static_printed = False


class ForkAnimator:
    """Priority-based Fork animation playback on a ForkStage."""

    def __init__(self, stage: ForkStage, speed: float = 1.0,
                 reduced_motion: Optional[bool] = None,
                 idle_enabled: bool = True,
                 rng: Optional[random.Random] = None) -> None:
        self.stage = stage
        self.speed = max(0.05, float(speed))
        if reduced_motion is None:
            reduced_motion = bool(
                os.environ.get("DAEMON_REDUCED_MOTION")
                or os.environ.get("DAEMON_NO_ANIM"))
        self.reduced_motion = bool(reduced_motion)
        self.idle_enabled = idle_enabled
        self._rng = rng or random.Random()

        self._cond = threading.Condition()
        self._thread: Optional[threading.Thread] = None
        self._shutdown = False
        self._request: Optional[dict] = None
        self._current: Optional[str] = None
        self._current_priority = -10**9
        self._playing = False
        self._generation = 0
        self._started = False
        self._cache: dict[tuple[str, int], tuple[Text, ...]] = {}
        self._agents: list[str] = []
        self._last_lines: list[Text] = []
        self._sprite_lines: list[Text] = []

    # ---------------------------------------------------------- status
    @property
    def current(self) -> Optional[str]:
        with self._cond:
            return self._current if self._playing else None

    @property
    def is_playing(self) -> bool:
        with self._cond:
            return self._playing

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Wait until no (non-idle) animation is playing."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while self._playing or self._request is not None:
                remaining = (None if deadline is None
                             else deadline - time.monotonic())
                if remaining is not None and remaining <= 0:
                    return False
                self._cond.wait(remaining)
            return not self._playing

    # ----------------------------------------------------------- frames
    def _frame_lines(self, name: str, index: int, pose: Any) -> list[Text]:
        key = (name, index)
        cached = self._cache.get(key)
        if cached is None:
            cached = tuple(rows_to_lines(render_pose(pose)))
            self._cache[key] = cached
        return [line.copy() for line in cached]

    def _compose(self, sprite_lines: list[Text]) -> list[Text]:
        lines = list(sprite_lines)
        if self._agents:
            lines.extend(self._agent_lines())
        return lines[: self.stage.height]

    def _draw_pose(self, name: str, index: int, pose: Any) -> None:
        self._sprite_lines = self._frame_lines(name, index, pose)
        lines = self._compose(self._sprite_lines)
        self._last_lines = lines
        self.stage.draw(lines)

    def _frame_delay(self, duration_ms: float) -> float:
        """Seconds for one frame: duration/speed, capped at MAX_FPS."""
        return max(float(duration_ms) / 1000.0 / self.speed, 1.0 / MAX_FPS)

    # ------------------------------------------------------------- play
    def play(self, name: str, priority: int = 0,
             loop: Optional[bool] = None) -> bool:
        """Request an animation. False if unknown or out-prioritized.

        Higher/equal priority interrupts the current animation;
        lower priority is refused only while a non-interruptible
        animation (startup/success/error/…) is playing.
        """
        animations = _animations()
        if name not in animations or not animations[name]:
            return False
        if self.reduced_motion or not self.stage.is_tty:
            frames = animations[name]
            index = len(frames) // 2 if name in _loops() else len(frames) - 1
            with self._cond:
                if (self._playing and priority < self._current_priority
                        and self._current in NON_INTERRUPTIBLE):
                    return False
                self._current = name
                self._current_priority = priority
                self._playing = False
                self._cond.notify_all()
            self._draw_pose(name, index, frames[index][0])
            return True
        with self._cond:
            if (self._playing and priority < self._current_priority
                    and self._current in NON_INTERRUPTIBLE):
                return False
            self._request = {
                "name": name,
                "priority": priority,
                "loop": (name in _loops()) if loop is None else bool(loop),
            }
            self._generation += 1
            self._started = True
            self._ensure_thread_locked()
            self._cond.notify_all()
        return True

    def start(self) -> None:
        """Start the worker (idle behaviour begins) without playing."""
        if self.reduced_motion or not self.stage.is_tty:
            return
        with self._cond:
            self._started = True
            self._ensure_thread_locked()
            self._cond.notify_all()

    def stop(self) -> None:
        """Stop playback, join the worker, restore the cursor."""
        with self._cond:
            self._shutdown = True
            self._request = None
            self._generation += 1
            thread = self._thread
            self._cond.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._cond:
            self._thread = None
            self._playing = False
            self._current = None
            self._cond.notify_all()
        self.stage.show_cursor()

    # ------------------------------------------------------------ agents
    def set_agents(self, count: int,
                   states: Optional[list[str]] = None) -> None:
        """Show mini-Fork clones for active sub-agents (cap 6 + '+N')."""
        count = max(0, int(count))
        states = list(states or [])
        self._agents = [
            states[i] if i < len(states) else "working"
            for i in range(count)
        ]
        if self._sprite_lines:
            self.stage.draw(self._compose(self._sprite_lines))
        elif count:
            self.stage.draw(self._compose([]))

    def clear_agents(self) -> None:
        """Merge settle: clones shrink away, then the row clears."""
        if not self._agents:
            return
        if self.stage.is_tty and not self.reduced_motion:
            total = len(self._agents)
            for remaining in (max(1, total // 2), 1):
                self._agents = self._agents[:remaining]
                if self._sprite_lines:
                    self.stage.draw(self._compose(self._sprite_lines))
                time.sleep(0.07 / self.speed)
        self._agents = []
        if self._sprite_lines:
            self.stage.draw(self._sprite_lines[: self.stage.height])

    def _agent_lines(self) -> list[Text]:
        shown = self._agents[:MAX_CLONES_SHOWN]
        if not shown:
            return []
        clones = [_fork.text_lines(_fork.TINY_ROWS) for _ in shown]
        lines: list[Text] = []
        for index in range(len(clones[0])):
            line = Text("  ")
            for clone in clones:
                line.append_text(clone[index])
                line.append("  ")
            lines.append(line)
        labels = Text("  ")
        for state in shown:
            labels.append(f"{state[:8]:<10}", style="grey58")
        extra = len(self._agents) - len(shown)
        if extra > 0:
            labels.append(f"+{extra} more", style="grey58")
        lines.append(labels)
        return lines

    # ------------------------------------------------------------ worker
    def _ensure_thread_locked(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._shutdown = False
            self._thread = threading.Thread(
                target=self._worker, name="fork-animator", daemon=True)
            self._thread.start()
            self.stage.hide_cursor()

    def _worker(self) -> None:
        try:
            while True:
                with self._cond:
                    while (not self._shutdown and self._request is None
                           and not (self.idle_enabled and self._started
                                    and _idle_variants())):
                        self._cond.wait()
                    if self._shutdown:
                        return
                    request = self._request
                    self._request = None
                    generation = self._generation
                if request is not None:
                    self._play_request(request, generation)
                else:
                    self._play_idle(generation)
        finally:
            with self._cond:
                self._playing = False
                self._current = None
                self._cond.notify_all()

    def _play_request(self, request: dict, generation: int) -> None:
        name = request["name"]
        frames = _animations().get(name) or []
        if not frames:
            return
        with self._cond:
            self._current = name
            self._current_priority = request["priority"]
            self._playing = True
            self._cond.notify_all()
        try:
            while True:
                for index, (pose, duration_ms) in enumerate(frames):
                    if not self._still_current(generation):
                        return
                    self._draw_pose(name, index, pose)
                    if not self._wait_frame(
                            self._frame_delay(duration_ms), generation):
                        return
                if not request["loop"]:
                    return
        finally:
            with self._cond:
                if generation == self._generation and self._request is None:
                    self._playing = False
                    self._current = None
                self._cond.notify_all()

    def _play_idle(self, generation: int) -> None:
        """Random idle variant at low FPS, then a random pause."""
        variants = [name for name in _idle_variants()
                    if name in _animations()]
        if not variants:
            with self._cond:
                self._cond.wait(0.5)
            return
        name = self._rng.choice(variants)
        frames = _animations()[name]
        with self._cond:
            self._current = name
            self._current_priority = -10
            self._playing = True
            self._cond.notify_all()
        try:
            for index, (pose, duration_ms) in enumerate(frames):
                if not self._still_current(generation):
                    return
                self._draw_pose(name, index, pose)
                # Idle runs at roughly half rate.
                if not self._wait_frame(
                        self._frame_delay(duration_ms) * 2, generation):
                    return
        finally:
            with self._cond:
                if generation == self._generation and self._request is None:
                    self._playing = False
                    self._current = None
                self._cond.notify_all()
        # Random pause between idle behaviours (interruptible).
        self._wait_frame(self._rng.uniform(0.8, 2.5) / self.speed,
                         generation)

    def _still_current(self, generation: int) -> bool:
        with self._cond:
            return not self._shutdown and generation == self._generation

    def _wait_frame(self, delay: float, generation: int) -> bool:
        """Sleep one frame; False if interrupted/shutting down."""
        deadline = time.monotonic() + delay
        with self._cond:
            while True:
                if self._shutdown or generation != self._generation:
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return True
                self._cond.wait(remaining)


def benchmark(iterations: int = 200) -> float:
    """Average uncached frame-render time in milliseconds."""
    animations = _animations()
    poses: list[Any] = []
    for frames in animations.values():
        poses.extend(pose for pose, _ in frames)
    if not poses:
        poses = [{}]
    start = time.perf_counter()
    for i in range(max(1, iterations)):
        rows = render_pose(poses[i % len(poses)])
        rows_to_lines(rows)
    elapsed = time.perf_counter() - start
    return elapsed * 1000.0 / max(1, iterations)
