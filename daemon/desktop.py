"""Native Linux session browser and agent console."""

import asyncio
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFileSystemModel,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from .config import Config, _atomic_write, _read_toml, toml_dumps
from .desktop_fork import Fork
from .security import redact
from .service import SessionService, add_profile

STYLE = """
QWidget {background:#18181B;color:#efedf6;font:10pt 'DejaVu Sans'}
QLabel#brand {font:bold 15pt 'DejaVu Sans';letter-spacing:3px}
QLabel#accent {color:#48D9E8;font-weight:bold}
QTreeView,QListWidget,QTextBrowser,QLineEdit,QComboBox,QSpinBox {
background:#09090B;border:1px solid #302e39;border-radius:7px;padding:7px;
selection-background-color:#513d89}
QTextBrowser {font-size:11pt;padding:14px}
QTreeView::item,QListWidget::item {padding:5px}
QPushButton,QTabBar::tab {background:#242428;padding:9px 13px;border-radius:6px}
QPushButton:hover,QTabBar::tab:selected {background:#40365c}
QPushButton#primary {background:#7656C8;color:white;font-weight:bold}
QPushButton:disabled {color:#888491;background:#242428}
QTabWidget::pane {border:0}
QProgressBar {background:#242428;border:0;max-height:4px}
QProgressBar::chunk {background:#48D9E8}
QSplitter::handle {width:10px}
"""


def save(values):
    # Only update user-owned keys. Never promote project or environment overrides.
    path = Config.load().user_path
    data = _read_toml(path) if path.exists() else {}
    for section, updates in values.items():
        data.setdefault(section, {}).update(updates)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, toml_dumps(data), mode=0o600)


def button(label, slot, parent, primary=False):
    b = QPushButton(label)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(lambda: slot())
    parent.addWidget(b)
    return b


class Reader(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)

    def loadResource(self, kind, url):
        # Model Markdown cannot read local images or contact remote hosts.
        return None

    def heading(self, label):
        self.moveCursor(QTextCursor.MoveOperation.End)
        color = "#48D9E8" if label == "DAEMON" else "#bda9fa"
        self.insertHtml(
            f'<p style="margin-top:20px"><b style="color:{color}">{escape(label)}</b></p>'
        )
        self.insertPlainText("\n")

    def show_diff(self, text):
        lines = []
        for line in text.splitlines():
            color = (
                "#48D9E8"
                if line.startswith("+")
                else "#F5A6AC"
                if line.startswith("-")
                else "#bda9fa"
                if line.startswith("@@")
                else "#efedf6"
            )
            lines.append(f'<span style="color:{color}">{escape(line)}</span>')
        self.setHtml("<pre>" + "\n".join(lines) + "</pre>")

    def write(self, text):
        self.moveCursor(QTextCursor.MoveOperation.End)
        self.insertPlainText(text)
        self.ensureCursorVisible()


class Window(QMainWindow):
    live = Signal(object)
    finished = Signal(object, str)

    def __init__(self, root):
        super().__init__()
        self.setStyleSheet(STYLE)
        self.setMinimumSize(820, 550)
        self.config = Config.load()
        self.resize(self.config.get("desktop.width", 1100), self.config.get("desktop.height", 740))
        self.service = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.runner = asyncio.Runner()
        self.loop = self.runner.get_loop()
        self.live.connect(self.event_received)
        self.finished.connect(self.complete)
        self.busy = self.closing = self.exiting = False
        self.dialog = None
        self.last = ""
        self.diffs = {}
        self.cards = {}
        self.commands = {}
        host = QWidget()
        self.setCentralWidget(host)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(18, 12, 18, 14)
        top = QHBoxLayout()
        layout.addLayout(top)
        top.addWidget(QLabel("DAEMON", objectName="brand"))
        top.addSpacing(20)
        self.project = button("Project", self.pick, top)
        self.route = button("Connecting…", self.select_model, top)
        top.addStretch()
        button("Commands   Ctrl K", self.palette, top)
        button("Settings", self.settings, top)
        split = QSplitter()
        layout.addWidget(split, 1)
        sidebar = QWidget()
        left = QVBoxLayout(sidebar)
        left.setContentsMargins(0, 0, 0, 0)
        self.fork = Fork()
        self.motion()
        left.addWidget(self.fork)
        button("New session    Ctrl N", self.new, left, True)
        left.addWidget(QLabel("SESSIONS"))
        self.sessions = QListWidget()
        self.sessions.itemActivated.connect(lambda item: self.resume())
        left.addWidget(self.sessions, 2)
        left.addWidget(QLabel("PROJECT FILES"))
        self.tree = QTreeView()
        self.fs = QFileSystemModel(self)
        self.fs.setReadOnly(True)
        self.tree.setModel(self.fs)
        self.tree.setHeaderHidden(True)
        for i in range(1, 4):
            self.tree.hideColumn(i)
        self.tree.activated.connect(self.file)
        left.addWidget(self.tree, 3)
        split.addWidget(sidebar)
        panel = QWidget()
        body = QVBoxLayout(panel)
        body.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        body.addWidget(self.tabs, 1)
        self.chat = Reader()
        self.welcome = False
        self.tabs.addTab(self.chat, "Conversation")
        self.tools = QTreeView()
        from PySide6.QtGui import QStandardItemModel

        self.calls = QStandardItemModel(self)
        self.tools.setModel(self.calls)
        self.tools.setHeaderHidden(True)
        self.tools.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)
        self.tools.setWordWrap(True)
        self.tabs.addTab(self.tools, "Tool activity")
        self.diff = Reader()
        self.tabs.addTab(self.diff, "Changes")
        self.source = Reader()
        self.tabs.addTab(self.source, "File")
        agents = QWidget()
        agent_layout = QVBoxLayout(agents)
        self.clone = Fork()
        self.clone.setFixedSize(128, 96)
        self.clone.hide()
        self.task = QLabel("No active reviewer")
        self.task.setWordWrap(True)
        self.task.setTextFormat(Qt.TextFormat.PlainText)
        self.brief = QLineEdit()
        self.brief.setPlaceholderText("What should the read-only reviewer check?")
        agent_layout.addWidget(self.clone)
        agent_layout.addWidget(self.task)
        agent_layout.addWidget(self.brief)
        self.review_button = button("Run reviewer", self.review, agent_layout)
        self.review_text = Reader()
        agent_layout.addWidget(self.review_text, 1)
        self.tabs.addTab(agents, "Agents")
        status = QHBoxLayout()
        body.addLayout(status)
        self.state = QLabel("Opening project", objectName="accent")
        status.addWidget(self.state)
        status.addStretch()
        self.usage = QLabel()
        status.addWidget(self.usage)
        self.copy_code = button("Copy code", self.copy_block, status)
        self.copy_code.hide()
        button("Copy reply", self.copy, status)
        button("Undo", self.undo, status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        body.addWidget(self.bar)
        row = QHBoxLayout()
        body.addLayout(row)
        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("Ask about this project…")
        self.prompt.returnPressed.connect(self.send)
        row.addWidget(self.prompt, 1)
        self.go = button("Send", self.send, row, True)
        self.stop = button("Stop", self.cancel, row)
        split.addWidget(panel)
        split.setSizes([225, 800])
        split.setStretchFactor(1, 1)
        for name, key, fn in [
            ("Commands", "Ctrl+K", self.palette),
            ("New session", "Ctrl+N", self.new),
            ("Stop", "Ctrl+.", self.cancel),
            ("Undo last change", "Ctrl+Z", self.undo),
            ("Open project", "Ctrl+O", self.pick),
            ("Resume selected", "Ctrl+R", self.resume),
            ("Edit last prompt", "Ctrl+E", self.edit),
            ("Regenerate", "Ctrl+Shift+R", self.regenerate),
            ("Fork playground", "Ctrl+Shift+F", self.fork.preview),
            ("Settings", "Ctrl+,", self.settings),
        ]:
            action = QAction(name, self)
            action.setShortcut(key)
            action.triggered.connect(lambda checked=False, f=fn: f())
            self.addAction(action)
            self.commands[f"{name}     {key}"] = fn
        self.sleep = QTimer(self, singleShot=True, interval=90000)
        self.sleep.timeout.connect(lambda: self.fork.play("sleeping") if not self.busy else None)
        QApplication.instance().installEventFilter(self)
        self.open(root)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
            self.sleep.start()
            if self.fork.state == "sleeping":
                self.fork.play("waking")
        return False

    def motion(self):
        self.fork.motion(
            self.config.get("desktop.animations", True)
            and not self.config.get("desktop.reduced_motion", False)
        )

    def palette(self):
        choices = list(self.commands)[1:]
        choices.extend("Open  " + p for p in self.recent)
        name, ok = QInputDialog.getItem(
            self, "Commands", "Select an action   ·   Esc closes dialogs", choices, 0, False
        )
        if ok:
            if name in self.commands:
                self.commands[name]()
            elif not self.busy:
                self.open(Path(name[6:]))

    def submit(self, fn, kind):
        self.busy = True
        self.kind = kind
        self.go.setEnabled(False)
        self.stop.setEnabled(kind in ("turn", "review"))
        self.review_button.setEnabled(False)
        self.state.setText(kind.capitalize() + "…")

        def work():
            try:
                result = fn()
            except asyncio.CancelledError:
                self.finished.emit(None, "Cancelled")
            except Exception as exc:
                self.finished.emit(None, redact(str(exc)) or type(exc).__name__)
            else:
                self.finished.emit(result, "")

        self.pool.submit(work)

    def release(self):
        if self.service:
            ctx = self.service.context
            self.service = None
            try:
                self.runner.run(ctx.adapter.close())
            finally:
                ctx.close()

    def open(self, root, sid=None, profile=None, model=None):
        if self.busy or not Path(root).is_dir():
            return
        self.root = Path(root).resolve()
        self.setWindowTitle("DAEMON  /  " + str(self.root))
        self.project.setText(self.root.name[:24] + "   ▾")
        self.tree.setRootIndex(self.fs.setRootPath(str(self.root)))
        self.recent = (
            [str(self.root)]
            + [
                p
                for p in getattr(self, "recent", self.config.get("desktop.recent", []))
                if p != str(self.root)
            ]
        )[:8]
        self.welcome = False
        self.copy_code.hide()
        self.chat.clear()
        self.chat.setPlaceholderText(
            "Ask about a file, inspect a change, or resume a session.\n\nCtrl K   Commands      Ctrl O   Open project      Ctrl .   Stop"
        )
        self.calls.clear()
        self.source.clear()
        self.tabs.setTabText(3, "File")
        self.task.setText("No active reviewer")
        self.review_text.clear()
        self.brief.clear()
        self.profile = profile
        self.diff.clear()
        self.cards.clear()
        self.last = ""
        self.reply = ""
        self.prompt.clear()
        self.tabs.setCurrentIndex(0)
        self.route.setText("Connecting…")
        self.refresh()

        def connect():
            self.release()
            return SessionService.open(self.root, self.live.emit, sid, profile, model)

        self.submit(connect, "opening")

    def refresh(self):
        self.history = SessionService.history(self.root)
        self.sessions.clear()
        self.sessions.addItems([redact(m.title or m.id) for m in self.history])

    def complete(self, result, error):
        self.busy = False
        self.stop.setEnabled(False)
        self.state.setText("Ready")
        if self.dialog:
            self.dialog.reject()
        if error:
            self.state.setText("Stopped")
            self.chat.write("\n" + error + "\n")
            self.tabs.setCurrentIndex(0)
            self.fork.play("idle" if "cancel" in error.lower() else "error")
            for card, _ in self.cards.values():
                card.setText("Stopped   " + card.text())
            self.cards.clear()
            self.refresh()
        elif self.kind == "connecting":
            if not self.closing:
                self.open(self.root, profile=result.id)
                return
        elif self.kind == "opening":
            self.service = result
            ctx = result.context
            self.route.setToolTip(ctx.model.model_id)
            self.route.setText(
                ("Demo · scripted" if ctx.model.provider == "demo" else ctx.model.provider)
                + "   /   "
                + ctx.model.model_id[:27]
                + "   ▾"
            )
            self.welcome = not ctx.session.messages
            if self.welcome:
                demo = ctx.model.provider == "demo"
                heading = "Scripted demo" if demo else "New session"
                hint = (
                    "Name an existing Python file to review a proposed docstring. "
                    "Connect a model in Settings for other tasks."
                    if demo
                    else "Ask about a file or describe a change. Review edits before they run."
                )
                self.chat.setHtml(
                    f'<p style="color:#48D9E8; margin-top:48px"><b>{heading.upper()}</b></p>'
                    f"<h1>{escape(self.root.name)}</h1><p>{hint}</p>"
                    '<p style="color:#bda9fa; margin-top:28px">Ctrl K &nbsp; Commands'
                    " &nbsp; &nbsp; Ctrl O &nbsp; Open project &nbsp; &nbsp; Ctrl . &nbsp; Stop</p>"
                )
            self.last = ctx.session.last_user_text() or ""
            for msg in ctx.session.messages:
                if msg.text:
                    if msg.role == "assistant":
                        self.chat.heading("DAEMON")
                        self.reply = redact(msg.text)
                        self.chat.textCursor().insertMarkdown(self.reply)
                    else:
                        self.chat.heading("YOU")
                        self.chat.write(redact(msg.text) + "\n")
            self.meter(ctx.session.usage.total_tokens, result.runtime.cost_estimate())
        elif self.kind == "undo":
            self.chat.write(f"\nRestored {result.restored} · removed {result.deleted}\n")
            self.tabs.setCurrentIndex(0)
            self.service.checkpoint_id = None
            self.diff.clear()
        elif self.kind == "turn":
            self.refresh()
            if self.reply:
                cursor = self.chat.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.setPosition(self.start, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                cursor.insertMarkdown(redact(self.reply))
                self.chat.ensureCursorVisible()
            if result.verification:
                self.chat.write("\n\nVerification   ·   " + redact(result.verification) + "\n")
        self.blocks = re.findall(r"^```[^\n]*\n(.*?)^```[ \t]*$", self.reply, re.M | re.S)
        self.copy_code.setVisible(bool(self.blocks))
        self.go.setEnabled(bool(self.service))
        self.review_button.setEnabled(bool(self.service))
        self.sleep.start()
        self.prompt.setFocus()
        if self.closing:
            self.close()

    def meter(self, tokens, cost):
        cap = self.service.context.config.get("limits.max_session_tokens")
        self.usage.setText(
            f"{tokens:,} tokens"
            + (f" / {int(cap):,}" if cap else "")
            + (f"    ≈ ${cost:.4f}" if cost is not None else "    Cost unknown")
        )
        self.bar.setVisible(bool(cap))
        if cap:
            pct = min(100, int(100 * tokens / int(cap)))
            self.bar.setValue(pct)
            self.bar.setStyleSheet("QProgressBar::chunk{background:#ffb766}" if pct >= 80 else "")

    def pick(self):
        if not self.busy:
            root = QFileDialog.getExistingDirectory(self, "Open project", str(self.root))
            if root:
                self.open(root)

    def new(self):
        self.open(self.root, profile=self.profile)

    def resume(self):
        index = self.sessions.currentRow()
        if index >= 0 and not self.busy:
            self.open(self.root, self.history[index].id)

    def file(self, index):
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import get_lexer_for_filename
        from pygments.util import ClassNotFound

        path = Path(self.fs.filePath(index)).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            return
        try:
            if path.stat().st_size > 500000:
                raise ValueError("Preview limited to 500 KB")
            text = redact(path.read_text("utf-8"))
            try:
                lexer = get_lexer_for_filename(path.name)
                self.source.setHtml(
                    highlight(text, lexer, HtmlFormatter(noclasses=True, style="monokai"))
                )
            except ClassNotFound:
                self.source.setPlainText(text)
        except (OSError, ValueError) as exc:
            self.source.setPlainText(str(exc))
        self.tabs.setTabText(3, path.name[:22])
        self.tabs.setCurrentIndex(3)

    def select_model(self):
        if self.busy or not self.service:
            return
        ctx = self.service.context
        models = [m.model_id for m in ctx.models]
        profiles = ctx.auth.store.profiles() if ctx.auth else []
        choices = models + ["Profile · " + p.id for p in profiles]
        item, ok = QInputDialog.getItem(
            self, "Provider and model", "Start a new session with", choices, 0, False
        )
        if ok:
            if item in models:
                self.open(
                    self.root,
                    profile="demo" if ctx.model.provider == "demo" else self.profile,
                    model=item,
                )
            else:
                self.open(self.root, profile=item.split(" · ", 1)[1])

    def settings(self):
        if self.busy:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Settings")
        form = QFormLayout(dialog)
        cap = QSpinBox()
        cap.setRange(0, 1000000000)
        cap.setSpecialValueText("Unlimited")
        cap.setValue(int(self.config.get("limits.max_session_tokens") or 0))
        form.addRow("Session token budget", cap)
        price = QDoubleSpinBox()
        price.setRange(0, 100000)
        price.setDecimals(4)
        price.setSpecialValueText("Unlimited")
        price.setValue(float(self.config.get("limits.max_cost_usd") or 0))
        form.addRow("Estimated cost cap (USD)", price)
        model = QComboBox()
        model.addItem("Automatic", "")
        if self.service:
            for m in self.service.context.models:
                if m.provider != "demo":
                    model.addItem(m.model_id, m.model_id)
        current = self.config.get("models.build") or ""
        if model.findData(current) < 0:
            model.addItem(current, current)
        model.setCurrentIndex(model.findData(current))
        form.addRow("Default coding model", model)
        flags = {}
        for key, label in [("animations", "Animate Fork"), ("reduced_motion", "Reduced motion")]:
            box = QCheckBox(label)
            box.setChecked(self.config.get("desktop." + key, key == "animations"))
            form.addRow(box)
            flags[key] = box
        form.addRow(QLabel("Theme   ·   Obsidian"))
        connect = QPushButton("Add provider…")
        connect.setEnabled(bool(self.service and self.service.context.auth))
        connect.clicked.connect(lambda: dialog.done(2))
        form.addRow(connect)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        choice = dialog.exec()
        if choice == 2:
            self.add_provider()
        elif choice:
            save(
                {
                    "desktop": {k: b.isChecked() for k, b in flags.items()},
                    "limits": {"max_session_tokens": cap.value(), "max_cost_usd": price.value()},
                    "models": {"build": model.currentData()},
                }
            )
            self.config = Config.load()
            self.motion()
            if self.service:
                ctx = self.service.context
                ctx.config._data["limits"]["max_session_tokens"] = Config.load(self.root).get(
                    "limits.max_session_tokens"
                )
                ctx.config._data["limits"]["max_cost_usd"] = Config.load(self.root).get(
                    "limits.max_cost_usd"
                )
                self.meter(ctx.session.usage.total_tokens, self.service.runtime.cost_estimate())

    def add_provider(self):
        from .providers.catalog import PROVIDERS

        dialog = QDialog(self)
        dialog.setWindowTitle("Verify and save provider")
        layout = QFormLayout(dialog)
        providers = QComboBox()
        providers.addItem("Choose a provider", None)
        for ident, descriptor in sorted(PROVIDERS.items()):
            if (
                ident not in {"demo", "custom"}
                and descriptor.base_url
                and "{" not in descriptor.base_url
            ):
                providers.addItem(
                    descriptor.name + ("" if descriptor.requires_key else "   ·   keyless"), ident
                )
        layout.addRow("Provider", providers)
        endpoint = QLabel()
        layout.addRow("Verify at", endpoint)
        secret = QLineEdit()
        secret.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addRow("API key", secret)
        vault = self.service.context.auth.vault
        layout.addRow(QLabel("Storage   ·   " + vault.security_level))
        if vault.warning:
            layout.addRow(QLabel(vault.warning))
        submit = QPushButton("Verify, save and start a new session")
        layout.addRow(submit)

        def update():
            secret.clear()
            choice = PROVIDERS.get(providers.currentData())
            endpoint.setText(choice.base_url if choice else "")
            secret.setEnabled(bool(choice and choice.requires_key))
            submit.setEnabled(bool(choice))

        providers.currentIndexChanged.connect(update)
        submit.clicked.connect(dialog.accept)
        update()
        if dialog.exec():
            provider = providers.currentData()
            key = secret.text().strip()
            secret.clear()
            self.submit(lambda: add_profile(self.service.context, provider, key), "connecting")

    def edit(self):
        if not self.busy:
            self.prompt.setText(self.last)
            self.prompt.setFocus()

    def regenerate(self):
        if self.last and not self.busy:
            self.edit()
            self.send()

    def copy_block(self):
        if not self.blocks:
            return
        idx = 1
        if len(self.blocks) > 1:
            idx, ok = QInputDialog.getInt(self, "Copy code", "Block number", 1, 1, len(self.blocks))
            if not ok:
                return
        QApplication.clipboard().setText(redact(self.blocks[idx - 1]))

    def copy(self):
        QApplication.clipboard().setText(
            self.chat.textCursor().selectedText().replace("\u2029", "\n") or redact(self.reply)
        )

    def send(self):
        text = self.prompt.text().strip()
        if self.busy or not self.service or not text:
            return
        self.prompt.clear()
        self.last = text
        self.reply = ""
        self.tabs.setCurrentIndex(0)
        if self.welcome:
            self.chat.clear()
            self.welcome = False
        self.copy_code.hide()
        self.chat.heading("YOU")
        self.chat.write(redact(text) + "\n")
        self.chat.heading("DAEMON")
        self.start = self.chat.textCursor().position()
        self.fork.play("thinking")
        self.submit(lambda: self.runner.run(self.service.send(text)), "turn")

    def review(self):
        brief = self.brief.text().strip()
        if not self.busy and self.service and brief:
            self.review_text.clear()
            self.submit(lambda: self.runner.run(self.service.review(brief)), "review")

    def cancel(self):
        if self.busy and self.kind in ("turn", "review") and self.service:
            self.loop.call_soon_threadsafe(self.service.cancel)

    def undo(self):
        if self.busy or not self.service:
            return
        key = self.service.checkpoint_id
        if not key:
            self.state.setText("No new checkpoint")
            return
        if (
            QMessageBox.question(
                self,
                "Restore checkpoint",
                f"Restore {key}? Later file edits may be lost and created files removed.",
                defaultButton=QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.submit(lambda: self.runner.run(self.service.undo(key)), "undo")

    def permission(self, e):
        self.fork.play("permission")
        self.state.setText("Review requested")
        dialog = QDialog(self)
        self.dialog = dialog
        dialog.setWindowTitle("Permission  /  " + e.name)
        dialog.resize(640, 420)
        layout = QVBoxLayout(dialog)
        view = Reader()
        view.show_diff(e.text + "\n\n" + self.diffs.pop(e.key, ""))
        layout.addWidget(view)
        row = QHBoxLayout()
        layout.addLayout(row)
        deny = button("Deny", dialog.reject, row)
        button("Allow once", dialog.accept, row)
        button("Always this session", lambda: dialog.done(2), row)
        deny.setDefault(True)
        answer = dialog.exec()
        self.dialog = None
        if self.busy:
            self.loop.call_soon_threadsafe(
                self.service.answer, e.key, answer in (1, 2), answer == 2
            )
            self.fork.play(self.pose(e.name) if answer else "thinking")
            self.state.setText(e.name if answer else "Denied")

    @staticmethod
    def pose(name):
        if name in ("edit_file", "write_file", "apply_patch"):
            return "coding"
        if "search" in name or name == "glob":
            return "searching"
        if "test" in name:
            return "debugging"
        if "command" in name:
            return "running"
        return "reading"

    def event_received(self, e):
        from PySide6.QtGui import QStandardItem

        if e.kind == "agent-start":
            self.fork.play("spawn")
            self.clone.motion(self.fork._motion)
            self.clone.show()
            self.clone.play("thinking")
            self.task.setText("Reviewer · running   /   " + e.text)
        elif e.kind == "agent-end":
            self.task.setText(
                ("Failed" if e.failed else "Finished") + "   /   " + self.brief.text()
            )
            self.clone.hide()
            self.fork.play("error" if e.failed else "merge")
        elif e.kind == "token" and self.kind == "review":
            self.review_text.write(redact(e.text))
        elif e.kind == "token":
            self.reply += e.text
            self.chat.write(redact(e.text))
        elif e.kind == "usage":
            self.meter(e.tokens, e.cost)
        elif e.kind == "diff":
            self.diffs[e.key] = e.text
            self.diff.show_diff(e.text)
        elif e.kind == "permission-request":
            self.permission(e)
        elif e.kind == "tool-start":
            self.state.setText(e.name)
            (self.clone if self.kind == "review" else self.fork).play(self.pose(e.name))
            card = QStandardItem(e.name + "   " + e.text)
            self.calls.appendRow(card)
            self.cards[e.key] = (card, time.monotonic())
            self.tools.expand(card.index())
        elif e.kind in ("tool-output", "tool-end"):
            pair = self.cards.get(e.key)
            if pair:
                card, t = pair
                card.appendRow(QStandardItem(e.text))
                if e.kind == "tool-end":
                    self.cards.pop(e.key, None)
                    card.setText(
                        ("Failed" if e.failed else "Done")
                        + f"   {time.monotonic() - t:.2f}s   "
                        + card.text()
                    )
                    (self.clone if self.kind == "review" else self.fork).play(
                        "error" if e.failed else "thinking"
                    )
            if e.name in ("edit_file", "apply_patch", "write_file") and e.kind == "tool-end":
                if not e.failed:
                    self.diff.show_diff(e.text)
                else:
                    self.diff.write("\n" + e.text)
        elif e.kind == "notice":
            self.state.setText(e.text[:36])
            self.state.setToolTip(e.text)
        elif e.kind == "done":
            self.fork.play("error" if e.failed else "success")

    def closeEvent(self, event):
        if self.exiting:
            return
        event.ignore()
        self.closing = True
        if self.busy:
            self.cancel()
            return
        self.exiting = True
        save({"desktop": {"width": self.width(), "height": self.height(), "recent": self.recent}})
        self.setEnabled(False)
        self.fork.play("shutdown")
        self.pool.submit(self.release)
        self.pool.submit(self.runner.close)
        self.pool.shutdown(wait=False)
        QTimer.singleShot(800, self.close)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    if root.resolve() in (Path.home(), Path("/")) or not root.is_dir():
        selected = QFileDialog.getExistingDirectory(None, "Choose a project", str(Path.home()))
        if not selected:
            return 0
        root = Path(selected)
    window = Window(root)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
