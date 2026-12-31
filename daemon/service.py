"""Single-owner turn lifecycle. Build contexts outside the asyncio loop.

Call send, answer, cancel and undo on the owning loop. Cross-thread
frontends schedule answer/cancel via loop.call_soon_threadsafe.
"""

import asyncio
from contextvars import ContextVar
from pathlib import Path

from .agent.runtime import AgentUI
from .agent.session import Session
from .context import build_context
from .errors import AuthError, DaemonError
from .events import LiveEvent
from .security import redact

# asyncio.wait_for schedules tool execution in a child task. Context follows
# that task, unlike id(current_task()), and separates concurrent reads.
_tool_key = ContextVar("tool_key", default=0)


class SessionService(AgentUI):
    def __init__(self, context, emit=None, runtime=None):
        self.context = context
        self.emit = emit or (lambda event: None)
        self.runtime = runtime or context.build_runtime(ui=self)
        self.active = None
        self.pending = {}
        self.serial = 0
        self.checkpoint_id = None
        self.reviewing = False
        self.failed_tool = False
        self._approval_lock = asyncio.Lock()

    @classmethod
    def terminal(cls, context, renderer, **options):
        return cls(context, runtime=context.build_runtime(ui=renderer, **options))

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
            ctx = build_context(
                workspace=root, session_id=session_id, profile_id=profile_id, model_id=model_id
            )
        except AuthError:
            if profile_id or session_id:
                raise
            ctx = build_context(workspace=root, profile_id="demo")
        if session_id and ctx.model.provider != meta.provider:
            ctx.close()
            raise DaemonError("Select the original provider before resuming.")
        ctx.permissions.review_edits = True
        ctx.session.acquire_lock()
        service = cls(ctx, emit)
        ctx.permissions.verification_approval = service.runtime._resolve_approval
        return service

    @staticmethod
    def history(root):
        return [
            m
            for m in Session.list_sessions(500)
            if Path(m.workspace).resolve() == Path(root).resolve()
        ]

    async def send(self, text):
        if self.active:
            raise DaemonError("A turn is already running.")
        self.failed_tool = False
        self.active = asyncio.current_task()
        try:
            if getattr(self.runtime, "ui", None) is self:
                from .hooks import HookRunner

                hook = await HookRunner(self.context.config, self.context.workspace).run(
                    "UserPromptSubmit", {"prompt": text}
                )
                if hook.blocked:
                    raise DaemonError("Blocked by hook: " + hook.message)
                if hook.additional_context:
                    text += "\n\n[hook context] " + hook.additional_context
            result = await self.runtime.run(text)
            self.emit(
                LiveEvent(
                    "done",
                    failed=self.failed_tool
                    or result.interrupted
                    or getattr(self.runtime, "verification_passed", None) is False,
                )
            )
            return result
        except Exception as exc:
            self.emit(LiveEvent("error", redact(str(exc)), failed=True))
            raise
        finally:
            self.active = None

    async def review(self, brief):
        """One isolated read-only reviewer, billed against the parent budget."""
        from .agent.orchestration import Orchestrator, SubagentSpec

        if self.active:
            raise DaemonError("A turn is already running.")
        ctx = self.context
        self.runtime._check_cost_limits()
        runner = Orchestrator(
            adapter_factory=lambda model: ctx.adapter_for_provider(model.provider),
            models={},
            default_model=ctx.model,
            workspace=ctx.workspace,
            config=ctx.config,
            memory=ctx.memory,
            index=ctx.index,
        )
        self.active = asyncio.current_task()
        self.reviewing = True
        self.failed_tool = False
        failed = True
        try:
            self.emit(LiveEvent("agent-start", redact(brief), "reviewer"))
            result = await runner.run_subagent(
                SubagentSpec("reviewer", brief, read_only=True), ui=self
            )
            if not result.ok:
                raise DaemonError(result.error)
            failed = self.failed_tool
            return result
        finally:
            self.active = None
            self.reviewing = False
            self.emit(LiveEvent("agent-end", name="reviewer", failed=failed))

    def cancel(self):
        if self.active:
            self.active.cancel()

    def answer(self, key, allow=False, remember=False):
        future = self.pending.get(key)
        if future and not future.done():
            future.set_result((allow is True, allow is True and remember is True))

    async def approval(self, decision):
        async with self._approval_lock:
            return await self._decide(decision)

    async def _decide(self, decision):
        self.serial += 1
        key = self.serial
        future = self.pending[key] = asyncio.get_running_loop().create_future()
        try:
            details = "\n".join(
                [decision.summary, *decision.files, *decision.reasons, *decision.details]
            )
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
        self.serial += 1
        _tool_key.set(self.serial)
        self.emit(LiveEvent("tool-start", redact(summary), name, self.serial))

    async def tool_line(self, tool, line):
        self.emit(LiveEvent("tool-output", redact(line), tool, _tool_key.get()))

    async def tool_end(self, name, output):
        self.failed_tool |= output.is_error
        self.emit(
            LiveEvent(
                "tool-end",
                redact(output.display or output.content),
                name,
                _tool_key.get(),
                output.is_error,
            )
        )

    async def usage(self, usage, cost_usd, cumulative_cost):
        if self.reviewing:
            # Child runtime records the ledger request. Roll it into the
            # parent session totals without recording the request twice.
            session = self.context.session
            session.add_usage(usage)
            if cost_usd is not None:
                self.runtime._cumulative_cost += cost_usd
                session.meta.estimated_cost_usd = self.runtime._cumulative_cost
            session.save_meta()
            cumulative_cost = self.runtime.cost_estimate()
        self.emit(
            LiveEvent("usage", tokens=self.context.session.usage.total_tokens, cost=cumulative_cost)
        )
        if self.reviewing:
            self.runtime._check_cost_limits()

    def checkpoint(self, checkpoint_id):
        self.checkpoint_id = checkpoint_id
        self.emit(LiveEvent("checkpoint", checkpoint_id))


class _ProfilePrompts:
    """The desktop submits a complete catalog selection, never saves on failure."""

    def info(self, message):
        pass

    warn = success = info

    def confirm(self, question, default=False):
        return False

    def prompt_secret(self, prompt):
        raise AuthError("Enter the provider key in Settings.")


def add_profile(context, provider, secret):
    """Run on the context's worker outside the asyncio event loop."""
    from .providers.catalog import PROVIDERS

    descriptor = PROVIDERS[provider]
    if not descriptor.base_url or "{" in descriptor.base_url or provider in {"custom", "demo"}:
        raise AuthError("Use daemon auth add for custom endpoints.")
    if descriptor.requires_key and not secret:
        raise AuthError("Enter the provider key in Settings.")
    if context.auth.store.find(provider, None):
        raise AuthError("Profile already configured. Select it in the model picker.")
    return context.auth.add(
        _ProfilePrompts(), provider=provider, key=secret if descriptor.requires_key else None
    )
