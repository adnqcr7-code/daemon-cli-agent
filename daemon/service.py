"""Single-owner turn lifecycle. Build contexts outside the asyncio loop.

Call send, answer, cancel and undo on the owning loop. Cross-thread
frontends schedule answer/cancel via loop.call_soon_threadsafe.
"""
import asyncio
from pathlib import Path

from .agent.runtime import AgentUI
from .agent.session import Session
from .context import build_context
from .errors import AuthError, DaemonError
from .events import LiveEvent
from .security import redact


class SessionService(AgentUI):
    def __init__(self, context, emit=None, runtime=None):
        self.context = context
        self.emit = emit or (lambda event: None)
        self.runtime = runtime or context.build_runtime(ui=self)
        self.active = None
        self.pending = {}
        self.serial = 0
        self.checkpoint_id = None

    @classmethod
    def open(cls, workspace, emit, session_id=None, profile_id=None, model_id=None):
        root = Path(workspace).resolve()
        if session_id:
            meta = Session.load(session_id).meta
            if Path(meta.workspace).resolve() != root:
                raise DaemonError("Open the original project before resuming.")
            if meta.provider == "demo":
                profile_id = "demo"
            model_id = model_id or meta.model
        try:
            ctx = build_context(workspace=root, session_id=session_id,
                                profile_id=profile_id, model_id=model_id)
        except AuthError:
            if profile_id or session_id:
                raise
            ctx = build_context(workspace=root, profile_id="demo")
        if session_id and ctx.model.provider != meta.provider:
            ctx.close()
            raise DaemonError("Select the original provider before resuming.")
        ctx.permissions.review_edits = True
        ctx.session.acquire_lock()
        return cls(ctx, emit)

    @staticmethod
    def history(root):
        return [m for m in Session.list_sessions(500)
                if Path(m.workspace).resolve() == Path(root).resolve()]

    async def send(self, text):
        if self.active:
            raise DaemonError("A turn is already running.")
        self.active = asyncio.current_task()
        try:
            result = await self.runtime.run(text)
            self.emit(LiveEvent("done", failed=result.interrupted or
                                getattr(self.runtime, "verification_passed", None) is False))
            return result
        except Exception as exc:
            self.emit(LiveEvent("error", redact(str(exc)), failed=True))
            raise
        finally:
            self.active = None

    def cancel(self):
        if self.active:
            self.active.cancel()

    def answer(self, key, allow=False, remember=False):
        future = self.pending.get(key)
        if future and not future.done():
            future.set_result((allow is True, allow is True and remember is True))

    async def approval(self, decision):
        self.serial += 1
        key = self.serial
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        try:
            details = "\n".join([decision.summary, *decision.files,
                                 *decision.reasons, *decision.details])
            if decision.diff_preview:
                self.emit(LiveEvent("diff", redact(decision.diff_preview), decision.tool, key))
            self.emit(LiveEvent("permission-request", redact(details), decision.tool, key))
            return await future
        finally:
            self.pending.pop(key, None)

    async def undo(self, checkpoint_id):
        if self.active:
            raise DaemonError("Stop the running turn before undo.")
        return await self.context.checkpoints.restore_report(checkpoint_id)

    async def text_delta(self, delta, *, thinking=False):
        if not thinking:
            self.emit(LiveEvent("token", delta))

    async def notice(self, message, level="info"):
        if level != "debug":
            self.emit(LiveEvent("notice", redact(message), failed=level == "warn"))

    async def tool_start(self, name, summary):
        self.emit(LiveEvent("tool-start", redact(summary), name, id(asyncio.current_task())))

    async def tool_line(self, tool, line):
        self.emit(LiveEvent("tool-output", redact(line), tool, id(asyncio.current_task())))

    async def tool_end(self, name, output):
        self.emit(LiveEvent("tool-end", redact(output.display or output.content),
                            name, id(asyncio.current_task()), output.is_error))

    async def usage(self, usage, cost_usd, cumulative_cost):
        self.emit(LiveEvent("usage", tokens=self.context.session.usage.total_tokens,
                            cost=cumulative_cost))

    def checkpoint(self, checkpoint_id):
        self.checkpoint_id = checkpoint_id
        self.emit(LiveEvent("checkpoint", checkpoint_id))
