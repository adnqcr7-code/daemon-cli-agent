"""Capture the installed Qt playground, using a fresh project and home."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from PySide6 import __version__
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QListWidget


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def sample(fork, state, seconds):
    fork.play(state)
    wait(500)
    start = time.perf_counter()
    cpu = time.process_time()
    wait(seconds * 1000)
    used = time.process_time() - cpu
    elapsed = time.perf_counter() - start
    assert fork.state == state and fork.timer.isActive()
    rss = Path("/proc/self/status").read_text().split("VmRSS:")[1].split()[0]
    return {
        "seconds": round(elapsed, 3),
        "cpu_seconds": round(used, 4),
        "one_cpu_percent": round(100 * used / elapsed, 3),
        "rss_MiB": round(int(rss) / 1024, 2),
    }


def movie(preview, choices, stage, directory):
    """Step every playground frame and encode native timer durations at 24 fps."""
    size = preview.grab().size()
    fps = 24
    command = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{size.width()}x{size.height()}",
        "-framerate",
        str(fps),
        "-i",
        "-",
        "-vcodec",
        "libx264rgb",
        "-crf",
        "0",
        "-preset",
        "ultrafast",
        "-threads",
        "1",
        str(directory / "playground.mp4"),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        total_ms, frames = 0, 0
        for row in range(choices.count()):
            choices.setCurrentRow(row)
            stage.play(choices.currentItem().text())
            for _ in range(stage._count):
                stage.timer.stop()
                total_ms += stage.timer.interval()
                QApplication.processEvents()
                image = preview.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
                if image.size() != size:
                    raise ValueError("Preview resized during recording")
                while frames < round(total_ms * fps / 1000):
                    encoder.stdin.write(image.constBits())
                    frames += 1
                stage._advance()
        stage.timer.stop()
    if encoder.returncode:
        raise subprocess.CalledProcessError(encoder.returncode, command)


def capture(window, directory, record):
    from daemon.desktop_fork import Fork

    preview = window.fork.preview()
    wait(100)
    choices = preview.findChild(QListWidget)
    stage = preview.findChild(Fork)
    # Representative poses in the original studio timeline. Stop the preview
    # timer for reproducible grabs without changing any application assets.
    poses = {
        "spawn": 35,
        "merge": 12,
        "error": 12,
        "coding": 9,
        "startup": 30,
        "shutdown": 7,
        "success": 16,
    }
    width = stage.width()
    height = stage.height() + 34
    sheet = QImage(4 * width, ((choices.count() + 3) // 4) * height, QImage.Format.Format_RGB32)
    sheet.fill(QColor("#18181b"))
    with QPainter(sheet) as painter:
        painter.setPen(QColor("#fafafa"))
        font = painter.font()
        font.setPixelSize(16)
        painter.setFont(font)
        for i in range(choices.count()):
            choices.setCurrentRow(i)
            name = choices.currentItem().text()
            assert name == stage.state
            stage.timer.stop()
            stage.index = poses.get(name, stage._count // 2)
            stage.repaint()
            QApplication.processEvents()
            assert preview.grab().save(str(directory / f"{i + 1:02}-{name}.png"))
            x, y = (i % 4) * width, (i // 4) * height
            painter.drawPixmap(x, y, stage.grab())
            painter.drawText(x + 30, y + height - 8, name.capitalize())
    assert sheet.save(str(directory / "sheet.png"))
    if record:
        movie(preview, choices, stage, directory)
    preview.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--movie", action="store_true", help="Encode Qt grabs with FFmpeg")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused destination.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        project = root / "project"
        project.mkdir()
        for key in list(os.environ):
            if key.startswith("DAEMON_"):
                del os.environ[key]
        os.environ.update(HOME=tmp, DAEMON_HOME=str(root / "data"), DAEMON_VAULT_BACKEND="plain")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from daemon.desktop import Window

        app = QApplication([])
        app.setStyle("Fusion")
        app.setQuitOnLastWindowClosed(False)
        window = Window(project)
        window.show()
        wait(2000)
        for _ in range(200):
            if not window.busy:
                break
            wait(100)
        assert not window.busy
        assert window.service is not None
        metrics = {
            "qt_platform": app.platformName(),
            "PySide6": __version__,
            "python": sys.version.split()[0],
        }
        for name in ("idle", "sleeping"):
            metrics[name] = sample(window.fork, name, args.seconds)
        directory = root / "proof"
        directory.mkdir()
        capture(window, directory, args.movie)
        report = json.dumps(metrics, indent=2)
        print(report)
        (directory / "metrics.json").write_text(report + "\n")
        with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(directory.iterdir()):
                archive.write(path, path.name)
        window.close()
        wait(1200)


if __name__ == "__main__":
    main()
