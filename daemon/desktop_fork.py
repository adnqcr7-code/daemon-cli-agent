"""Native, transparent Fork. The studio's indexed frames include its spring simulation."""

from __future__ import annotations

import random
import string
from functools import lru_cache

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QVBoxLayout, QWidget

from .ui.fork_studio import STATE_MAP, _load, studio_fps, studio_frame_count

_ALIASES = {
    **STATE_MAP,
    "split": "splitting",
    "boot": "visor-boot",
    "sleep": "sleeping",
    "wake": "waking-up",
    "shutdown": "shutdown",
}
_ONCE = {"visor-boot": 1500, "waking-up": 940, "success": 1740, "error": 1460, "merging": 1700}
_WAVE = [
    (0, 0),
    (0, 1),
    (-2, -3),
    (-3, -6),
    (-2, -8),
    (0, -7),
    (-2, -6),
    (-4, -7),
    (-2, -8),
    (0, -7),
    (-2, -5),
    (-2, -2),
    (0, 1),
    (0, 0),
]
_INDICES = bytes.maketrans((string.digits + string.ascii_lowercase).encode(), bytes(range(36)))


@lru_cache(maxsize=384)
def frame(name: str, index: int) -> QImage:
    """Decode only frames we actually show. The cache is shared across all clones."""
    data = _load()
    w, h = data["width"], data["height"]
    if name == "shutdown":
        # Lift the original left paw, with anticipation and a soft landing.
        img = frame("idle", 14 if index in (2, 3) else 0).copy()
        x, y = _WAVE[index]
        paw = img.copy(12, 33, 5, 6)
        with QPainter(img) as painter:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(12, 33, 2, 6, Qt.GlobalColor.transparent)
            painter.fillRect(14, 33, 1, 6, QColor(data["palette"][1]))
            painter.fillRect(15, 33, 2, 6, QColor(data["palette"][2]))
            if x < 0:
                # The studio torso curves inward near the raised paw.
                # Connect the wrist behind it even at the widest swing.
                painter.fillRect(14 + x, 36 + y, 3 - x, 3, QColor(data["palette"][1]))
                painter.fillRect(14 + x, 37 + y, 2 - x, 1, QColor(data["palette"][3]))
            painter.drawImage(12 + x, 33 + y, paw)
        return img
    raw = data["animations"][name]["frames"][index].encode().translate(_INDICES)
    indexed = QImage(raw, w, h, w, QImage.Format.Format_Indexed8)
    indexed.setColorTable([0] + [QColor(c).rgba() for c in data["palette"][1:]])
    return indexed.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


class Fork(QWidget):
    names = [
        "startup",
        "idle",
        "thinking",
        "reading",
        "searching",
        "coding",
        "running",
        "debugging",
        "permission",
        "success",
        "error",
        "spawn",
        "merge",
        "sleeping",
        "waking",
        "shutdown",
        "walking",
        "dance",
        "sneeze",
        "tail-chase",
        "rubber-duck",
        "bug-snack",
        "ship-it",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(64, 48)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._advance)
        self._motion = True
        self._preview = False
        self.play("startup")

    def sizeHint(self):
        return QSize(128, 96)

    def motion(self, enabled: bool):
        if enabled != self._motion:
            self._motion = enabled
            self.play(self.state)

    def play(self, name: str):
        self.timer.stop()
        self.state = name
        self._key = _ALIASES.get(name, name)
        self.setAccessibleName(f"Fork · {name}")
        self._count = len(_WAVE) if self._key == "shutdown" else studio_frame_count(self._key)
        self.index = 0
        if not self._motion:
            self.index = {
                "visor-boot": 39,
                "splitting": 35,
                "idle": 0,
                "error": 10,
                "success": 12,
            }.get(self._key, self._count // 2)
        self._schedule()

    def _schedule(self):
        self.update()
        if not self.isVisible():
            return
        key = self._key
        if not self._motion:
            if key in _ONCE and not self._preview:
                self.timer.start(_ONCE[key])
            return
        if key == "shutdown":
            delay = 54
        elif key in _ONCE:
            delay = _ONCE[key] // self._count
        elif key == "idle":
            # Vary the time between glances without slowing down blinks.
            delay = random.randint(90, 132)
            if self.index in (0, 12, 21, 43):
                delay += random.randint(200, 1800)
        else:
            delay = round(1000 / studio_fps(key))
        self.timer.start(delay)

    def _advance(self):
        if not self._motion:
            self.play("idle")
            return
        self.index += 1
        if self.index == self._count:
            if self._key == "shutdown":
                self.index -= 1
                return
            if self._key in _ONCE and not self._preview:
                self.play("idle")
                return
            # Keep the split visible until the last agent returns.
            self.index = 34 if self._key == "splitting" and not self._preview else 0
        self._schedule()

    def showEvent(self, event):
        self._schedule()

    def hideEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        image = frame(self._key, self.index)
        # Round in physical pixels, including on fractional-DPI monitors.
        ratio = self.devicePixelRatioF()
        w, h = round(self.width() * ratio), round(self.height() * ratio)
        scale = max(1, min(w // image.width(), h // image.height()))
        sw, sh = scale * image.width(), scale * image.height()
        with QPainter(self) as painter:
            painter.scale(1 / ratio, 1 / ratio)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.drawImage(QRect((w - sw) // 2, (h - sh) // 2, sw, sh), image)

    def preview(self):
        """A separate stage so previewing cannot mask a live permission request."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Fork playground")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.resize(614, 470)
        layout = QHBoxLayout(dialog)
        choices = QListWidget()
        choices.setFixedWidth(158)
        choices.addItems(self.names)
        layout.addWidget(choices)
        column = QVBoxLayout()
        layout.addLayout(column, 1)
        stage = Fork(dialog)
        stage._preview = True
        stage.motion(self._motion)
        column.addWidget(stage, 1)
        caption = QLabel()
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(caption)

        def select(name):
            stage.play(name)
            caption.setText(f"{name.capitalize()}   ·   {stage._count} frames")

        choices.currentTextChanged.connect(select)
        choices.setCurrentRow(0)
        dialog.show()
        return dialog
