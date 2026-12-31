"""Run with a fresh output directory and system pytest available in bubblewrap."""

import os
import sys
import tempfile
import time
from pathlib import Path


def main(tmp, output):
    os.environ["DAEMON_HOME"] = str(tmp / "isolated-home")
    for key in tuple(os.environ):
        if key.startswith("DAEMON_") and key != "DAEMON_HOME":
            del os.environ[key]
    from daemon.desktop import QApplication, QMessageBox, QTimer, Window

    app = QApplication([])
    app.setStyle("Fusion")
    root = tmp / "example"
    root.mkdir()
    target = root / "a.py"
    target.write_text("def add(x, y):\n    return x + y\n")
    t = time.monotonic()
    w = Window(root)
    w.show()
    app.processEvents()
    print("visible", time.monotonic() - t)

    def wait():
        start = time.monotonic()
        while w.busy:
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() - start < 25
        app.processEvents()
        print(w.state.text(), w.fork.state)

    def capture(name):
        assert w.grab().save(str(output / (name + ".png")))

    wait()
    print("ready", time.monotonic() - t)
    capture("launch")
    assert w.service and w.service.context.model.provider == "demo"
    assert w.service.context.shell_policy.sandbox_level == "full"
    sid = w.service.context.session.meta.id
    assert w.service.context.auth is None or not w.service.context.auth.store.profiles()

    def tick():
        if w.clone.isVisible() and not (output / "clone.png").exists():
            capture("clone")
        if w.dialog:
            name = w.dialog.windowTitle().split()[-1]
            assert name in {"edit_file", "run_command", "run_tests"}
            w.dialog.grab().save(str(output / (name + ".png")))
            w.dialog.accept()
        elif isinstance(app.activeModalWidget(), QMessageBox):
            box = app.activeModalWidget()
            box.button(QMessageBox.StandardButton.Yes).click()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(100)
    w.file(w.fs.index(str(target)))
    app.processEvents()
    capture("source")
    assert "return" in w.source.toPlainText()
    w.prompt.setText("add a docstring to a.py")
    w.send()
    wait()
    capture("chat")
    assert '"""' in target.read_text()
    for i, label in [(1, "tools"), (2, "diff")]:
        w.tabs.setCurrentIndex(i)
        app.processEvents()
        capture(label)
    w.undo()
    wait()
    assert '"""' not in target.read_text()
    capture("undo")
    w.open(root, sid)
    wait()
    capture("resume")
    assert w.last
    w.tabs.setCurrentIndex(4)
    w.brief.setText("Review a.py")
    w.review()
    wait()
    capture("review")
    assert "Finished" in w.task.text()
    w.tabs.setCurrentIndex(0)
    (root / "test_wait.py").write_text(
        "def test_wait():\n    from pathlib import Path\n    import time\n    Path('started').touch()\n    time.sleep(25)\n    Path('finished').touch()\n"
    )
    w.prompt.setText("add a docstring to a.py")
    w.send()
    limit = time.monotonic() + 20
    while w.busy and not (root / "started").exists() and time.monotonic() < limit:
        app.processEvents()
        time.sleep(0.01)
    print("verification started", (root / "started").exists(), w.state.text())
    assert (root / "started").exists()
    capture("running")
    cancel = time.monotonic()
    w.stop.click()
    wait()
    print("stop", time.monotonic() - cancel)
    assert w.service.context.session.meta.status == "interrupted"
    assert not (root / "finished").exists()
    capture("stop")
    w.undo()
    wait()
    assert '"""' not in target.read_text()
    w.open(root, sid)
    wait()
    assert w.last
    capture("resumed-interrupt")

    def close_settings():
        box = app.activeModalWidget()
        box.grab().save(str(output / (box.windowTitle() + ".png")))
        box.reject()

    QTimer.singleShot(150, close_settings)
    w.settings()
    QTimer.singleShot(150, close_settings)
    w.add_provider()
    timer.stop()
    w.close()
    QTimer.singleShot(1400, app.quit)
    app.exec()


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir()
    with tempfile.TemporaryDirectory() as scratch:
        main(Path(scratch), output)
