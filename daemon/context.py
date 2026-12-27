"""Wiring: assemble a fully configured Daemon runtime from config + auth.

Used by the REPL, `daemon run/plan/review/research` and the doctor command
so every entry point shares identical construction semantics.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from pathlib import Path

from .agent.runtime import AgentRuntime
from .agent.session import Session, SessionMeta
from .auth.manager import AuthManager
from .checkpoints import CheckpointManager
from .config import Config, daemon_home
from .errors import AuthError, DaemonError, ModelError
from .log import get_logger, setup_logging
from .mcp import McpManager, McpRemoteTool
from .memory import MemoryStore
from .models import ModelRegistry, RemoteModel, pick_role_model
from .permissions import PermissionEngine
from .project import ProjectIndex
from .providers.catalog import provider_by_id
from .providers.registry import AdapterRegistry, custom_descriptor
from .security import redactor
from .tools import ToolRegistry, default_registry

_logger = get_logger("context")


@dataclass
class DaemonContext:
    config: Config
    workspace: Path
    home: Path
    renderer: object | None = None
    auth: AuthManager | None = None
    models: list[RemoteModel] = field(default_factory=list)
    adapter = None
    model: RemoteModel | None = None
    registry: ToolRegistry = field(default_factory=ToolRegistry)
    permissions: PermissionEngine | None = None
    session: Session | None = None
    memory: MemoryStore | None = None
    checkpoints: CheckpointManager | None = None
    index: ProjectIndex | None = None
    mcp: McpManager | None = None
    interactive: bool = True
    # P0-1 shell policy resolved in build_context (backend, whether
    # the shell tool is enabled, and why). None before build_context.
    shell_policy: object = None
    # Active environment (§2.4), resolved in build_context: the name,
    # and its directory under ~/.daemon/envs/<name>/ (None when no env
    # is active). Memory + Reflex state scope to it; the config
    # fragment already layered in Config.load.
    env_name: str | None = None
    env_dir: Path | None = None
    # P0-3: perf_counter() timestamp of the build_context() call that
    # produced this context (None for hand-built contexts). The runtime
    # consumes it as the start of its setup_s window, so setup covers
    # context build (index, registry, plugins, auth) rather than just
    # AgentRuntime.run(). Recording a timestamp is the whole change —
    # build order and eagerness are untouched (see runtime.py: the
    # index is prompt content, checkpoints/worktrees/subagents are
    # already lazy, and MCP attach is a CLI-level step).
    setup_started_at: float | None = None
    _mcp_clients: list = field(default_factory=list)

    # ------------------------------------------------------------ factories

    def build_runtime(self, *, ui=None, session=None, role="build",
                      extra_context=None, registry=None,
                      system_prompt=None) -> AgentRuntime:
        return AgentRuntime(
            adapter=self.adapter,
            model=self.model,
            registry=registry or self.registry,
            permissions=self.permissions,
            session=session or self.session,
            ui=ui,
            config=self.config,
            workspace=self.workspace,
            memory=self.memory,
            checkpoints=self.checkpoints,
            index=self.index,
            role=role,
            system_prompt=system_prompt,
            extra_context=extra_context,
            env_dir=self.env_dir,
            setup_started_at=self.setup_started_at,
        )

    def adapter_for_provider(self, provider_id: str):
        """Adapter for a model's provider: reuse the active adapter when the
        provider matches, else try another stored profile for it."""
        if self.model is not None and provider_id == self.model.provider:
            return self.adapter
        if self.auth is None:
            raise AuthError("No credential store available for multi-provider models.")
        profile = self.auth.store.find(provider_id) or \
            self.auth.store.find(provider_id, None)
        if profile is None:
            raise ModelError(
                f"No stored profile for provider '{provider_id}' (needed by a "
                f"role model). Add one with 'daemon auth add'.")
        key = self.auth.store.resolve_key(profile)
        descriptor = provider_by_id(provider_id) or custom_descriptor(
            profile.provider, profile.endpoint or "")
        return AdapterRegistry().create(
            descriptor, api_key=key, endpoint=profile.endpoint,
            config=self.config)

    def close(self) -> None:
        for client in self._mcp_clients:
            try:
                asyncio.run(client.close())
            except RuntimeError:
                pass
        if self.auth is not None:
            self.auth.close()
        if self.session is not None:
            # Release the resume lock (V5) so a later context in the
            # same process (tests, embedded use) can resume it.
            self.session.release_lock()


def build_context(
    *,
    workspace: Path | None = None,
    config: Config | None = None,
    renderer=None,
    interactive: bool = True,
    assume_yes: bool = False,
    session_id: str | None = None,
    profile_id: str | None = None,
    model_id: str | None = None,
    role: str = "build",
    require_auth: bool = True,
    select_model: bool = True,
    refresh_models: bool = False,
    allow_unsandboxed_shell: bool = False,
    no_shell: bool = False,
) -> DaemonContext:
    """Assemble providers, models, tools, permissions and session state."""
    # P0-3: the setup clock starts here so the runtime's setup_s
    # covers this whole assembly (see DaemonContext.setup_started_at).
    _setup_started_at = time.perf_counter()
    workspace = (Path(workspace) if workspace else Path.cwd()).resolve()
    home = daemon_home()
    home.mkdir(parents=True, exist_ok=True)
    setup_logging(home)
    config = config or Config.load(workspace)

    ctx = DaemonContext(config=config, workspace=workspace, home=home,
                        renderer=renderer, interactive=interactive,
                        setup_started_at=_setup_started_at)
    # Active environment (§2.4): resolved once here; the fragment
    # already layered in Config.load, and memory/reflex scope to it.
    from .config import active_env_dir, active_env_name

    ctx.env_name = active_env_name(home)
    ctx.env_dir = active_env_dir(home)
    ctx.index = ProjectIndex(workspace, config=config)
    try:
        ctx.index.build()
    except OSError as exc:
        _logger.warning("project index failed: %s", exc)
    ctx.memory = MemoryStore(workspace, home=home, env_dir=ctx.env_dir)
    ctx.checkpoints = CheckpointManager(workspace)
    ctx.mcp = McpManager(config, workspace)

    # ---- provider + model --------------------------------------------------
    auth = None
    try:
        auth = AuthManager(config)
    except DaemonError as exc:
        if require_auth:
            raise
        _logger.warning("auth unavailable: %s", exc)
    ctx.auth = auth

    if profile_id == "demo":
        # Built-in scripted demo provider (reserved profile id "demo"):
        # no credentials, no stored profile, no network. Selected via
        # `daemon demo`, `daemon run --provider demo`, or the eval target
        # `demo=demo-scripted`. Never touches the user's real profiles.
        descriptor = provider_by_id("demo")
        if descriptor is None:  # pragma: no cover - catalog row is static
            raise DaemonError("Demo provider missing from the catalog.")
        ctx.adapter = AdapterRegistry().create(descriptor, config=config)
        try:
            ctx.models = asyncio.run(ctx.adapter.list_models())
        finally:
            asyncio.run(ctx.adapter.close())  # clients bind to loops
        if select_model:
            ctx.model = (_select_model(ctx.models, model_id, role, config)
                         if model_id else ctx.models[0])
    elif auth is not None:
        profile = auth.store.get(profile_id) if profile_id else auth.store.active()
        if profile_id and profile is None:
            raise AuthError(
                f"Credential profile '{profile_id}' does not exist. "
                "Run 'daemon auth list' to see configured profiles.")
        if profile is None and require_auth:
            raise AuthError(
                "No provider credentials configured. Run 'daemon auth add' "
                "and paste an API key - Daemon will detect the provider.",
                hint="Local models: 'daemon auth add --provider ollama' "
                     "needs no key.")
        if profile is not None:
            key = auth.store.resolve_key(profile)
            if key:
                redactor().register(key)
            descriptor = provider_by_id(profile.provider) or custom_descriptor(
                "Custom endpoint", profile.endpoint or "")
            ctx.adapter = AdapterRegistry().create(
                descriptor, api_key=key, endpoint=profile.endpoint,
                config=config)
            model_registry = ModelRegistry(home)
            try:
                ctx.models = asyncio.run(model_registry.load_async(
                    ctx.adapter, profile.id, refresh=refresh_models))
            finally:
                asyncio.run(ctx.adapter.close())  # clients bind to loops
            _logger.info("loaded %d models for profile %s",
                         len(ctx.models), profile.id)
            if select_model:
                preferred = model_id or profile.default_model
                ctx.model = _select_model(ctx.models, preferred, role, config)
        elif require_auth:
            raise AuthError("The active profile has no usable credential.")

    # ---- tools + permissions -------------------------------------------------
    ctx.registry = default_registry()
    from .plugins import load_plugins

    plugin_result = load_plugins(workspace, config, ctx.registry)
    if plugin_result.failed:
        _logger.warning("plugins not loaded: %s",
                        ", ".join(f"{name} ({reason})"
                                  for name, reason in plugin_result.failed))
    # P0-1 shell policy (fail-closed): resolved once here, the shared
    # startup path, so every entry point (run/demo/plan/REPL) agrees.
    # The policy is attached to the config so the shell tool itself
    # enforces the same decision (it cannot see CLI flags any other
    # way — runtime.py builds its ToolContext from config alone).
    # When the shell is disabled the tool is also unregistered, so
    # the agent cannot call it at all; a direct call still refuses
    # cleanly via the tool's own check.
    from .sandbox import emit_shell_policy_warning, resolve_shell_policy

    policy = resolve_shell_policy(
        config, allow_unsandboxed=allow_unsandboxed_shell,
        no_shell=no_shell)
    ctx.shell_policy = policy
    config.shell_policy = policy
    emit_shell_policy_warning(policy)
    if not policy.shell_enabled:
        ctx.registry.unregister("run_command")
    rules = config.get("permissions.rules") or []
    ttl_raw = config.get("permissions.session_grant_ttl_minutes")
    try:
        grant_ttl = float(ttl_raw) if ttl_raw is not None else None
    except (TypeError, ValueError):
        grant_ttl = None
    ctx.permissions = PermissionEngine(
        workspace, rules=rules,
        approver=(renderer.approve if renderer is not None and interactive
                  else None),
        assume_yes=assume_yes or bool(config.get("permissions.assume_yes")
                                      and not interactive),
        session_grant_ttl_minutes=grant_ttl,
    )

    # ---- session ---------------------------------------------------------------
    if session_id:
        # Resuming takes the session's exclusive lock (V5): a second
        # concurrent resume fails loudly instead of interleaving
        # transcript appends with this one.
        ctx.session = Session.load(session_id, lock=True)
    else:
        ctx.session = Session(meta=SessionMeta(
            workspace=str(workspace),
            provider=(ctx.model.provider if ctx.model else ""),
            model=(ctx.model.model_id if ctx.model else ""),
            role=role, env=(ctx.env_name or "")))
    from .log import audit_status

    ctx.session.meta.audit_ok = audit_status()[0]
    return ctx


def _select_model(models: list[RemoteModel], preferred: str | None,
                  role: str, config: Config) -> RemoteModel:
    if preferred:
        for model in models:
            if model.model_id == preferred:
                return model
        raise ModelError(
            f"Model '{preferred}' is not available on the active profile. "
            f"Run 'daemon models list' to see what is.")
    return pick_role_model(config, role, models)


async def attach_mcp_tools(ctx: DaemonContext, *, renderer=None) -> int:
    """Connect enabled+trusted MCP servers and register their tools.

    Untrusted servers are NOT connected: their tools stay invisible until
    the user reviews and approves them (`daemon mcp enable`).
    """
    registered = 0
    manager = ctx.mcp
    if manager is None:
        return 0
    for server in manager.servers():
        if not server.enabled:
            continue
        if not server.trusted:
            if renderer is not None:
                await renderer.notice(
                    f"MCP server '{server.id}' is enabled but not reviewed; "
                    f"run 'daemon mcp enable {server.id}' after review.",
                    level="warn")
            continue
        client = server.client()
        try:
            await client.initialize()
            tools = await client.list_tools()
        except Exception as exc:  # noqa: BLE001
            if renderer is not None:
                await renderer.notice(
                    f"MCP server '{server.id}' failed: {exc}", level="warn")
            continue
        for spec in tools:
            try:
                tool = McpRemoteTool(server.id, client, spec, trusted=True)
                ctx.registry.register(tool, replace=True)
                registered += 1
            except Exception as exc:  # noqa: BLE001
                _logger.warning("mcp tool registration failed: %s", exc)
        ctx._mcp_clients.append(client)
        if renderer is not None:
            await renderer.notice(
                f"MCP '{server.id}': {len(tools)} tool(s) registered",
                level="success")
    return registered


def skill_loader(ctx: DaemonContext):
    from .skills import SkillLibrary

    return SkillLibrary(user_dir=ctx.home / "skills",
                        project_dir=ctx.workspace / ".daemon" / "skills")
