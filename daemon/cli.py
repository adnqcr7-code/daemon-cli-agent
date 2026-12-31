"""Daemon command-line interface.

Commands:
  daemon                     interactive engineering agent
  daemon init                initialize a project
  daemon auth ...            credentials (add/list/remove/test/switch/models)
  daemon models ...          model inspection and selection
  daemon run / plan / review / research
  daemon design ... / build from <design-url>
  daemon tools / agents / mcp / sessions / memory / config
  daemon worktree / repomap / optimize / reflex
  daemon doctor              environment diagnostics
  daemon version
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import warnings
from pathlib import Path

import click

from . import __version__
from .config import Config, daemon_home
from .errors import AuthError, DaemonError
from .log import get_logger, setup_logging
from .security import redact

_logger = get_logger("cli")

# Parsing project files with ast.parse (repomap/codeintel) emits
# SyntaxWarnings for the *user's* code (e.g. invalid escape sequences);
# those are not Daemon's warnings and must not splatter over the UI.
warnings.filterwarnings("ignore", category=SyntaxWarning)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


class ClickIO:
    """PromptIO implementation over click for auth flows."""

    def info(self, message: str) -> None:
        click.secho(message, fg="cyan")

    def warn(self, message: str) -> None:
        click.secho(message, fg="yellow")

    def success(self, message: str) -> None:
        click.secho(message, fg="green")

    def prompt_secret(self, prompt: str) -> str:
        return click.prompt(prompt, hide_input=True).strip()

    def ask_text(self, prompt: str, default: str | None = None) -> str:
        return click.prompt(prompt, default=default, show_default=True)

    def ask_choice(self, question: str, options: list[tuple[str, str]]) -> str:
        click.echo(question)
        for index, (value, label) in enumerate(options, start=1):
            click.echo(f"  {index}. {label}")
        while True:
            raw = click.prompt("Choose", type=str).strip()
            if raw.isdigit() and 1 <= int(raw) <= len(options):
                return options[int(raw) - 1][0]
            for value, _ in options:
                if raw.lower() == value:
                    return value
            click.echo(f"Enter 1-{len(options)} or a name.")

    def confirm(self, question: str, default: bool = False) -> bool:
        return click.confirm(question, default=default)


def _workspace_option(func):
    return click.option("--workspace", "-w", type=click.Path(
        exists=True, file_okay=False, path_type=Path),
        default=None, help="Project directory (default: cwd)")(func)


def _fail(exc: DaemonError) -> None:
    click.secho(f"error: {redact(str(exc))}", fg="red", err=True)
    if getattr(exc, "hint", None):
        click.secho(f"hint: {redact(exc.hint)}", fg="yellow", err=True)
    sys.exit(exc.exit_code)


def _make_renderer(config: Config, *, plain: bool = False, theme: str | None = None):
    from .diffs import diff_budget_from_config
    from .ui.render import Renderer
    from .ui.themes import resolve_theme

    max_lines, max_tokens = diff_budget_from_config(config)
    return Renderer(resolve_theme(theme or config.theme_name()), plain=plain,
                    diff_max_lines=max_lines, diff_max_tokens=max_tokens)


def _echo(message: str, *, color: str | None = None) -> None:
    click.secho(redact(message), fg=color)


# ---------------------------------------------------------------------------
# Root: interactive agent
# ---------------------------------------------------------------------------


class DaemonGroup(click.Group):
    """Handle expected errors even for the installed daemon.cli:main entry point."""

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except DaemonError as exc:
            _fail(exc)


@click.group(cls=DaemonGroup, invoke_without_command=True)
@click.version_option(__version__, prog_name="daemon")
@click.option("--workspace", "-w", type=click.Path(exists=True, file_okay=False,
                                                   path_type=Path), default=None)
@click.option("--model", "-m", default=None, help="Model id for this session")
@click.option("--theme", default=None, help="Terminal theme")
@click.option("--session", "-s", default=None, help="Resume a session id")
@click.option("--plain", is_flag=True, help="Plain (uncoloured) output")
@click.pass_context
def main(ctx: click.Context, workspace: Path | None, model: str | None,
         theme: str | None, session: str | None, plain: bool) -> None:
    """Daemon - the open-source AI engineering agent for your terminal."""
    # Logging (and with it the audit trail) is initialised at the CLI
    # entry, before ANY command runs - not only on paths that build a
    # context - so permission decisions can never fall into an
    # uninitialised audit() no-op during a real run (v0.5.0 §3).
    try:
        setup_logging(daemon_home())
    except OSError as exc:
        from .log import mark_audit_unavailable

        mark_audit_unavailable(f"{type(exc).__name__}: {exc}")
    if ctx.invoked_subcommand is not None:
        return
    _launch_repl(workspace=workspace, model=model, theme=theme,
                 session_id=session, plain=plain, check_updates=True)


def _launch_repl(*, workspace: Path | None, model: str | None, theme: str | None,
                 session_id: str | None, plain: bool,
                 research: bool = False, check_updates: bool = False,
                 initial_prompt: str | None = None) -> None:
    from .context import build_context
    from .ui.repl import Repl, run_research_repl

    try:
        config = Config.load(workspace or Path.cwd())
        renderer = _make_renderer(config, plain=plain, theme=theme)
        try:
            ctx = build_context(workspace=workspace, config=config,
                                renderer=renderer, interactive=True,
                                session_id=session_id, model_id=model,
                                role="research" if research else "build")
        except AuthError:
            # Front door (v0.9.0 §2.2): a fresh install with no
            # credentials still gets a working REPL, on the scripted
            # demo provider, instead of dying on AuthError. The demo
            # is offered up front by the REPL (per-run, never saved
            # as a profile); nothing here writes a credential.
            click.secho(
                "No credentials configured — starting in demo mode "
                "(scripted demo provider: no API key, no network). "
                "Run 'daemon auth add' to use a real model.",
                fg="yellow")
            ctx = build_context(workspace=workspace, config=config,
                                renderer=renderer, interactive=True,
                                session_id=session_id, model_id=model,
                                profile_id="demo", require_auth=False,
                                role="research" if research else "build")
            demo_mode = True
        else:
            demo_mode = False
        if ctx.session is not None and ctx.session.resumed_interrupted:
            click.secho(
                "This session's previous run was interrupted mid-run "
                "(the process died); resuming from the last completed "
                "turn in its journal.", fg="yellow")
    except DaemonError as exc:
        _fail(exc)
    updates: list[str] = []
    if check_updates and not demo_mode and config.get("updates.check", True):
        from threading import Thread

        from .update_check import check_for_update

        def refresh():
            latest = check_for_update(__version__, daemon_home())
            if latest:
                updates.append(latest)

        # Never block the first prompt or write over a live terminal.
        Thread(target=refresh, daemon=True).start()
    try:
        if research:
            run_research_repl(ctx, renderer)
        else:
            Repl(ctx, renderer, initial_prompt=initial_prompt,
                 demo_mode=demo_mode).start()
        if updates:
            click.secho(f"Daemon {updates[0]} available · pipx upgrade daemon-agent",
                        fg="yellow", err=True)
    except DaemonError as exc:
        _fail(exc)
    finally:
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


@main.command()
@click.argument("path", type=click.Path(file_okay=False), default=".")
def init(path: str) -> None:
    """Initialize .daemon/ project state (config, memory, skills).

    Idempotent and non-destructive: files that already exist are
    never overwritten (a project that customized its config or
    AGENTS.md keeps its own words), and missing pieces are added.
    """
    workspace = Path(path).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    daemon_dir = workspace / ".daemon"
    for sub in ("memory", "skills", "checkpoints", "plans"):
        (daemon_dir / sub).mkdir(parents=True, exist_ok=True)
    config_path = daemon_dir / "config.toml"
    if not config_path.exists():
        config_path.write_text(_INIT_CONFIG, encoding="utf-8")
    agents_path = workspace / "AGENTS.md"
    if not agents_path.exists():
        agents_path.write_text(_INIT_AGENTS_MD, encoding="utf-8")
    gitignore = workspace / ".gitignore"
    entry = ".daemon/checkpoints/\n"
    if gitignore.exists():
        content = gitignore.read_text("utf-8")
        if ".daemon/checkpoints" not in content:
            gitignore.write_text(content.rstrip("\n") + "\n" + entry, "utf-8")
    else:
        gitignore.write_text(entry, encoding="utf-8")
    from .project import ProjectIndex

    index = ProjectIndex(workspace)
    index.build()
    _echo(f"Initialized {daemon_dir}", color="green")
    _echo(index.summary())


# Commented project config written by `daemon init`. Everything is a
# comment, so a fresh project runs on defaults; uncomment a line to
# change it. The filename is the codebase's real one: project config
# is read from .daemon/config.toml (see Config.load).
_INIT_CONFIG = """\
# Daemon project configuration.
# Docs: https://github.com/adnqcr7-code/daemon-cli-agent/blob/main/docs/configuration.md
# Uncomment a line to change it; everything below is a default.

# Default model for this project (provider id + model id).
# [model]
# provider = "anthropic"
# default = "claude-sonnet-4-5"

# Permission rules: first match wins; ALLOW / ASK / DENY.
# [[permissions.rules]]
# tool = "shell"
# command = "rm -rf *"
# effect = "deny"

# Shell sandbox: commands are disabled when isolation is unavailable.
# [sandbox]
# shell = true

# Reflex: the kernel watches thinking and injects pre-built answers
# for certified structural facts. Hard signals stay off.
# [optimization.reflex]
# enabled = true
# hard_signals = false

# Limits.
# [limits]
# max_cost_usd = 5.0
# tool_timeout_s = 120
"""

# Standing instructions for the agent in this project, written by
# `daemon init`. The user edits this file; init never overwrites it.
_INIT_AGENTS_MD = """\
# AGENTS.md

Standing instructions for Daemon in this project. Edit freely —
`daemon init` never overwrites this file.

- Work in this repository only; do not touch files outside it.
- Before changing code, read the files you plan to touch.
- Run the project's tests before finishing a task.
- Ask before anything destructive (deleting files, force-pushing,
  publishing, spending money).
"""


# ---------------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------------


@main.group()
def auth() -> None:
    """Manage provider credentials."""


@auth.command("add")
@click.option("--provider", default=None, help="Skip detection: provider id")
@click.option("--base-url", default=None, help="Custom OpenAI-compatible endpoint")
@click.option("--label", default=None, help="Account label (multiple accounts)")
@click.option("--env", "env_var", default=None,
              help="Import credential from an environment variable")
@click.option("--api-key", default=None,
              help="Non-interactive key (scripting; prefer the prompt)")
@click.option("--no-verify", is_flag=True, help="Store without verification")
def auth_add(provider: str | None, base_url: str | None, label: str | None,
             env_var: str | None, api_key: str | None, no_verify: bool) -> None:
    """Add a credential; Daemon detects the provider automatically."""
    from .auth.manager import AuthManager

    try:
        manager = AuthManager()
        manager.add(ClickIO(), key=api_key, provider=provider,
                    base_url=base_url, label=label, env_var=env_var,
                    verify=not no_verify)
        manager.close()
    except DaemonError as exc:
        _fail(exc)


@auth.command("list")
def auth_list() -> None:
    """List stored profiles (never the secrets)."""
    from .auth.manager import AuthManager

    try:
        manager = AuthManager()
    except DaemonError as exc:
        _fail(exc)
    profiles = manager.store.profiles()
    active = manager.store.active()
    if not profiles:
        _echo("No profiles. Run: daemon auth add", color="yellow")
        return
    for profile in profiles:
        marker = "*" if active and profile.id == active.id else " "
        endpoint = f"  endpoint {profile.endpoint}" if profile.endpoint else ""
        source = f"  env ${profile.env_var}" if profile.env_var else "  vault"
        default = f"  default model {profile.default_model}" \
            if profile.default_model else ""
        _echo(f"{marker} {profile.id}{source}{endpoint}{default}")
    _echo(f"credential storage: {manager.vault.security_level}")
    if manager.vault.warning:
        _echo(f"warning: {manager.vault.warning}", color="yellow")
    manager.close()


@auth.command("remove")
@click.argument("profile_id")
def auth_remove(profile_id: str) -> None:
    from .auth.manager import AuthManager

    try:
        manager = AuthManager()
        removed = manager.store.remove(profile_id)
        manager.close()
    except DaemonError as exc:
        _fail(exc)
    _echo(f"Removed {removed.id}" if removed else f"No profile {profile_id}",
          color="green" if removed else "yellow")


@auth.command("test")
@click.argument("profile_id", required=False)
def auth_test(profile_id: str | None) -> None:
    """Verify credentials by listing models."""
    from .auth.manager import AuthManager

    try:
        manager = AuthManager()
        ok = manager.test(ClickIO(), profile_id)
        manager.close()
    except DaemonError as exc:
        _fail(exc)
    sys.exit(0 if ok else 1)


@auth.command("switch")
@click.argument("profile_id")
def auth_switch(profile_id: str) -> None:
    from .auth.manager import AuthManager

    try:
        manager = AuthManager()
        profile = manager.switch(profile_id)
        manager.close()
    except DaemonError as exc:
        _fail(exc)
    _echo(f"Active profile: {profile.id}", color="green")


@auth.command("models")
@click.argument("profile_id", required=False)
def auth_models(profile_id: str | None) -> None:
    """List models discovered for a profile."""
    from .auth.manager import AuthManager

    try:
        manager = AuthManager()
        profile, models = manager.models(ClickIO(), profile_id)
        manager.close()
    except DaemonError as exc:
        _fail(exc)
    renderer = _make_renderer(Config.load())
    renderer.models_table(models)


# ---------------------------------------------------------------------------
# providers
# ---------------------------------------------------------------------------


@main.group()
def providers() -> None:
    """Inspect provider capabilities."""


@providers.command("list")
@click.option("--json", "as_json", is_flag=True,
              help="Machine-readable output")
def providers_list(as_json: bool) -> None:
    """List every catalogued provider with its capability manifest."""
    from .providers.catalog import iter_providers
    from .providers.manifest import manifest_for

    manifests = [manifest_for(descriptor.id)
                 for descriptor in iter_providers()]
    if as_json:
        click.echo(json.dumps(
            [manifest.to_json() for manifest in manifests if manifest],
            indent=2))
        return
    for manifest in manifests:
        if manifest is None:
            continue
        tools = ("tools" if manifest.tool_calling else
                 "no tools" if manifest.tool_calling is False else
                 "tools unknown")
        reasoning = manifest.reasoning_mode or "reasoning unknown"
        click.echo(f"{manifest.provider_id:<14} {manifest.provider_name} "
                   f"({manifest.protocol}) — {tools}, {reasoning}")


@providers.command("show")
@click.argument("provider_id")
@click.option("--model", "model_id", default=None,
              help="Merge in one model's record (context window, pricing)")
@click.option("--json", "as_json", is_flag=True,
              help="Machine-readable output")
def providers_show(provider_id: str, model_id: str | None,
                   as_json: bool) -> None:
    """Show the capability manifest for one provider."""
    from .providers.manifest import manifest_for

    manifest = manifest_for(provider_id, model_id)
    if manifest is None:
        raise click.ClickException(f"Unknown provider: {provider_id}")
    if as_json:
        click.echo(json.dumps(manifest.to_json(), indent=2))
        return
    click.echo(f"{manifest.provider_name} ({manifest.provider_id}, "
               f"{manifest.protocol})")
    if manifest.model_id:
        click.echo(f"model: {manifest.model_id}")
    for label, value in (
            ("context window", manifest.context_window),
            ("tool calling", manifest.tool_calling),
            ("parallel tool calls", manifest.parallel_tool_calls),
            ("reasoning", manifest.reasoning),
            ("reasoning mode", manifest.reasoning_mode),
            ("reasoning trace field", manifest.reasoning_trace_field),
            ("max output tokens", manifest.max_output_tokens),
            ("prompt-cache TTL (s)", manifest.cache_ttl_seconds),
            ("input price / Mtok", manifest.input_price_per_mtok),
            ("output price / Mtok", manifest.output_price_per_mtok)):
        click.echo(f"  {label}: {value if value is not None else 'unknown'}")


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------


@main.group()
def models() -> None:
    """Inspect and select models."""


@models.command("list")
@click.option("--refresh", is_flag=True, help="Bypass the cache")
@_workspace_option
def models_list(refresh: bool, workspace: Path | None) -> None:
    config = Config.load(workspace)
    from .context import build_context

    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, require_auth=True,
                            select_model=False, refresh_models=refresh)
    except DaemonError as exc:
        _fail(exc)
    renderer = _make_renderer(config)
    try:
        renderer.models_table(ctx.models)
    finally:
        ctx.close()


@models.command("recommend")
@click.option("--task", default="coding",
              type=click.Choice(["coding", "planning", "research",
                                 "review", "cheap"]))
@_workspace_option
def models_recommend(task: str, workspace: Path | None) -> None:
    """Rank available models for a task, with reasons."""
    config = Config.load(workspace)
    from .context import build_context
    from .models import recommend

    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False)
    except DaemonError as exc:
        _fail(exc)
    try:
        for rec in recommend(ctx.models, task)[:5]:
            click.secho(f"{rec.headline}", fg="cyan")
            for reason in rec.reasons:
                click.echo(f"    - {reason}")
            click.echo(f"    score {rec.score}")
    finally:
        ctx.close()


@models.command("set")
@click.argument("role", type=click.Choice(["default", "coding", "planning",
                                           "research", "review"]))
@click.argument("model_id")
def models_set(role: str, model_id: str) -> None:
    """Configure the model used for a role."""
    config = Config.load()
    dotted = "default_model" if role == "default" else f"models.{role}"
    config.set_user(dotted, model_id)
    _echo(f"{dotted} = {model_id}", color="green")


# ---------------------------------------------------------------------------
# run / plan / review / research
# ---------------------------------------------------------------------------


def _run_create_plan(goal: str, model: str | None, profile: str | None,
                     workspace: Path | None, assume_yes: bool,
                     allow_unsandboxed_shell: bool = False,
                     no_shell: bool = False) -> None:
    """`daemon run --plan <goal>`: draft the plan, persist it, STOP."""
    from .context import build_context
    from .plans import PlanStore, draft_plan

    config = Config.load(workspace)
    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, assume_yes=assume_yes,
                            model_id=model, profile_id=profile,
                            allow_unsandboxed_shell=allow_unsandboxed_shell,
                            no_shell=no_shell)
    except DaemonError as exc:
        _fail(exc)
    try:
        record = asyncio.run(draft_plan(ctx, goal, created_by="cli"))
    except DaemonError as exc:
        _fail(exc)
    finally:
        ctx.close()
    store = PlanStore(ctx.workspace)
    _echo(f"plan {record.id} created (not executed)", color="green")
    _echo(f"  file: {store.path_for(record)}")
    for task in record.tasks:
        _echo(f"  {task.id}. {task.title}")
    _echo("Edit it with: "
          f"daemon plan --edit {record.id} (the edit is recorded in "
          f"the event kernel)")
    _echo(f"Then execute with: daemon run --execute-plan {record.id}")
    _echo("The plan is re-validated before it runs; only edits "
          "recorded with `daemon plan --edit` (or /edit-plan in the "
          "REPL) are honored — a file rewritten any other way is "
          "refused, forged hash or not.")


def _run_execute_plan(plan_id: str, model: str | None, profile: str | None,
                      workspace: Path | None, assume_yes: bool,
                      as_json: bool, allow_unsandboxed_shell: bool = False,
                      no_shell: bool = False) -> None:
    """`daemon run --execute-plan <id>`: load, re-hash, broker-approve,
    execute."""
    from .agent.planner import TaskTracker
    from .agent.runtime import AgentUI
    from .context import attach_mcp_tools, build_context
    from .events import emit_plan_approved
    from .plans import PlanError, PlanStore, run_plan_tasks, verify_approved

    config = Config.load(workspace)
    store = PlanStore(workspace or Path.cwd())
    try:
        record = store.load(plan_id)
    except DaemonError as exc:
        _fail(exc)
    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, assume_yes=assume_yes,
                            model_id=model, profile_id=profile,
                            allow_unsandboxed_shell=allow_unsandboxed_shell,
                            no_shell=no_shell)
    except DaemonError as exc:
        _fail(exc)
    if as_json:
        ui = AgentUI()  # silent: --json emits machine-readable output only
        approver = None  # no prompt in --json mode: the gate refuses
    else:
        ui = _make_renderer(config, plain=not sys.stdout.isatty())
        approver = ui.approve
    ctx.renderer = ui
    approved = ctx.permissions.approve_plan(
        plan_id=record.id, goal=record.goal, task_count=len(record.tasks),
        files=[file for task in record.tasks for file in task.files],
        plan_hash=record.hash, tasks=list(record.tasks), approver=approver)
    if not approved:
        if as_json:
            click.echo(json.dumps({"ok": False, "plan": record.id,
                                   "error": "plan execution not approved"}))
        else:
            _echo("plan execution not approved — nothing ran.",
                  color="yellow")
        ctx.close()
        raise SystemExit(1)
    # The approval binds to the kernel record (review round 1,
    # R1-3a): the hash is recorded under DAEMON_HOME, outside the
    # workspace, and the file is re-read and checked against it
    # before anything executes — a forged plan with a recomputed
    # self-stored hash, or an edit after approval, refuses here.
    # An approval the kernel could not record is no approval.
    seq = emit_plan_approved(ctx.session.meta.id, record.plan,
                             via="run --execute-plan",
                             plan_id=record.id, plan_hash=record.hash)
    if seq is None:
        ctx.close()
        _fail(PlanError(
            "plan approval could not be recorded in the event "
            "kernel — refusing to execute"))
    try:
        record = store.load(plan_id)
        verify_approved(record)
    except DaemonError as exc:
        ctx.close()
        _fail(exc)
    runtime = ctx.build_runtime(ui=ui)
    tracker = TaskTracker()
    tracker.load(record.plan)
    try:
        asyncio.run(attach_mcp_tools(ctx, renderer=ui))
        done = asyncio.run(
            run_plan_tasks(runtime, tracker, renderer=ui))
    except DaemonError as exc:
        _fail(exc)
    finally:
        ctx.close()
    if as_json:
        click.echo(json.dumps({
            "ok": done, "plan": record.id,
            "tasks": [{"id": task.id, "title": task.title,
                       "status": task.status} for task in tracker.plan.tasks],
        }, indent=2))
    else:
        _echo("plan executed: all tasks done"
              if done else "plan stopped early: a task failed",
              color="green" if done else "yellow")
    raise SystemExit(0 if done else 1)


@main.command()
@click.argument("task", required=False)
@click.option("--model", "-m", default=None)
@click.option("--profile", default=None,
              help="Credential profile to use without changing the active profile")
@click.option("--provider", default=None,
              help="Credential-less built-in provider: 'demo' (scripted, "
                   "not a real model) - runs offline with no API key")
@click.option("--plan", "plan_create", is_flag=True,
              help="Plan mode: create a plan from TASK and stop "
                   "(execute it later with --execute-plan)")
@click.option("--execute-plan", "plan_execute", default=None,
              help="Execute a stored plan by id (broker approval required)")
@click.option("--yes", "assume_yes", is_flag=True,
              help="Assume-yes for permission prompts (CI/scripting)")
@click.option("--answer-only", is_flag=True,
              help="Print only the final answer to stdout (no tool output).")
@click.option("--json", "as_json", is_flag=True, help="Structured output")
@click.option("--worktree", is_flag=True,
              help="Run in an isolated git worktree on a daemon/<task> branch")
@click.option("--allow-unsandboxed-shell", "allow_unsandboxed_shell",
              is_flag=True,
              help="P0-1: when sandboxing was requested but no backend "
                   "is available, run the shell tool unsandboxed anyway "
                   "(same as DAEMON_ALLOW_UNSANDBOXED=1)")
@click.option("--no-shell", is_flag=True,
              help="P0-1: run without the shell tool (headless/CI); "
                   "shell-requiring work refuses cleanly")
@_workspace_option
def run(task: str | None, model: str | None, profile: str | None,
        assume_yes: bool, as_json: bool, worktree: bool,
        workspace: Path | None, provider: str | None = None,
        plan_create: bool = False,
        plan_execute: str | None = None,
        allow_unsandboxed_shell: bool = False,
        no_shell: bool = False, answer_only: bool = False) -> None:
    """Run one task non-interactively. Use TASK '-' to read stdin.

    Exit 0 on completion, 2 for usage/config errors, 3 for credentials,
    4 for provider errors, 10 for budget limits and 130 on interruption.
    """
    from .context import attach_mcp_tools, build_context

    if allow_unsandboxed_shell and no_shell:
        raise click.UsageError(
            "--allow-unsandboxed-shell and --no-shell cannot be combined.")

    if answer_only and (as_json or plan_create or plan_execute is not None):
        raise click.UsageError("--answer-only cannot be combined with JSON or plan modes.")
    if task == "-":
        task = sys.stdin.read().strip()

    if provider is not None:
        if provider != "demo":
            raise click.UsageError(
                f"--provider only supports 'demo' (the scripted built-in); "
                f"use --profile for stored credentials, not '{provider}'.")
        if profile is not None:
            raise click.UsageError("--provider demo cannot be combined "
                                   "with --profile.")
        profile = "demo"  # reserved profile id: see context.build_context

    if plan_create or plan_execute is not None:
        # Plan mode (§2.3): create persists and STOPS; execute is a
        # separate invocation through the broker gate. --yes never
        # substitutes for plan approval (see approve_plan).
        # NOTE: the spec's single-option spelling `daemon run --plan
        # <id>` is unimplementable with the pinned click 8.5.1 —
        # flag_value never consumes a value, nargs="?" without const
        # crashes inside click, and Option rejects const — so create
        # and execute are two options with the same semantics.
        if plan_create and plan_execute is not None:
            raise click.UsageError(
                "--plan and --execute-plan cannot be combined.")
        if worktree:
            raise click.UsageError(
                "--plan/--execute-plan cannot be combined with --worktree.")
        if plan_create:
            if not task:
                raise click.UsageError(
                    "--plan needs a goal: daemon run --plan '<goal>'")
            _run_create_plan(task, model, profile, workspace, assume_yes,
                             allow_unsandboxed_shell,
                             no_shell)
            return
        if task:
            raise click.UsageError(
                "--execute-plan <id> takes no TASK argument.")
        _run_execute_plan(plan_execute, model, profile, workspace,
                          assume_yes, as_json, allow_unsandboxed_shell,
                          no_shell)
        return
    if not task:
        raise click.UsageError("Missing argument 'TASK'.")

    worktree_info = None
    if worktree:
        from .worktree import WorktreeManager

        base = (workspace or Path.cwd()).resolve()
        try:
            worktree_info = WorktreeManager().create(base, task)
        except DaemonError as exc:
            _fail(exc)
        workspace = worktree_info.path
        if not (as_json or answer_only):
            _echo(f"worktree: {worktree_info.path} "
                  f"(branch {worktree_info.branch})", color="cyan")
    ctx = None
    try:
        config = Config.load(workspace or Path.cwd())
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, assume_yes=assume_yes,
                            model_id=model, profile_id=profile,
                            allow_unsandboxed_shell=allow_unsandboxed_shell,
                            no_shell=no_shell)
        from daemon.agent.runtime import AgentUI

        if ctx.model is not None and ctx.model.provider == "demo" \
                and not as_json:
            click.secho("demo provider: SCRIPTED demonstration - not a real "
                        "model, no network, no API key.", fg="yellow", err=answer_only)

        if as_json or answer_only:
            ui = AgentUI()  # silent: --json emits machine-readable output only
        else:
            ui = _make_renderer(config,
                                plain=not sys.stdout.isatty())
        ctx.renderer = ui
        runtime = ctx.build_runtime(ui=ui)

        async def execute():
            await attach_mcp_tools(ctx, renderer=ui)
            from .service import SessionService
            return await SessionService(ctx, runtime=runtime).send(task)

        result = asyncio.run(execute())
    except DaemonError as exc:
        if as_json:
            click.echo(json.dumps({"ok": False, "error": redact(str(exc)),
                                   "hint": redact(exc.hint or "")}))
            sys.exit(exc.exit_code)
        _fail(exc)
    finally:
        if ctx is not None:
            ctx.close()
    if as_json:
        click.echo(json.dumps({
            "ok": not result.interrupted,
            "text": result.text,
            "provider": ctx.model.provider,
            "model": ctx.model.model_id,
            "steps": result.steps,
            "tool_calls": result.tool_calls,
            "permission_prompts": result.permission_prompts,
            "duration_s": round(result.duration_s, 3),
            # P0-3: per-phase breakdown; the eval harness picks this up
            # into the report's per-run timing (see evaluation._timing).
            "timing": result.timing,
            "usage": ctx.session.usage.to_json(),
            "cost_usd": result.cost_usd,
            "files_changed": result.files_changed,
            "verification": result.verification,
            "worktree": ({"path": str(worktree_info.path),
                          "branch": worktree_info.branch}
                         if worktree_info else None),
        }, indent=2))
    elif answer_only:
        click.echo(result.text)
    else:
        # the streamed text was already printed live by the renderer;
        # only files/verification summary is added here
        if result.files_changed:
            _echo("changed: " + ", ".join(result.files_changed), color="green")
        if worktree_info is not None:
            _echo(f"worktree kept: {worktree_info.path} "
                  f"(branch {worktree_info.branch}) - review it, merge it, "
                  "or remove it with `daemon worktree remove "
                  f"{worktree_info.slug}`", color="cyan")
    if result.interrupted:
        sys.exit(130)


@main.command()
@click.argument("task")
@click.option("--yes", "assume_yes", is_flag=True,
              help="Assume-yes for permission prompts (CI/scripting)")
@click.option("--json", "as_json", is_flag=True, help="Structured output")
@click.option("--worktree", is_flag=True,
              help="Run in an isolated git worktree on a daemon/<task> branch")
@click.option("--allow-unsandboxed-shell", "allow_unsandboxed_shell",
              is_flag=True,
              help="P0-1: when sandboxing was requested but no backend "
                   "is available, run the shell tool unsandboxed anyway "
                   "(same as DAEMON_ALLOW_UNSANDBOXED=1)")
@click.option("--no-shell", is_flag=True,
              help="P0-1: run without the shell tool (headless/CI)")
@_workspace_option
def demo(task: str, assume_yes: bool, as_json: bool, worktree: bool,
         workspace: Path | None, allow_unsandboxed_shell: bool = False,
         no_shell: bool = False) -> None:
    """Run a task against the built-in SCRIPTED demo provider.

    Not a real model: deterministic, offline, no API key. It exercises
    the real harness (tools, permissions, checkpoints) so a fresh
    install can prove a full run with zero credentials.
    """
    run.callback(task=task, model=None, profile=None,
                 assume_yes=assume_yes, as_json=as_json, worktree=worktree,
                 workspace=workspace, provider="demo",
                 allow_unsandboxed_shell=allow_unsandboxed_shell,
                 no_shell=no_shell)


@main.command("eval")
@click.option("--target", multiple=True, required=True,
              help="Run against PROFILE=MODEL_ID; use =MODEL_ID for the active profile")
@click.option("--tasks", "task_file", type=click.Path(exists=True, dir_okay=False,
                                                      path_type=Path),
              default=None, help="Evaluation task JSON file")
@click.option("--output", type=click.Path(dir_okay=False, path_type=Path),
              default=None, help="Write the JSON report to this path")
@click.option("--report", "report_path",
              type=click.Path(dir_okay=False, path_type=Path),
              default=None, help="Write the JSON report to this path "
              "(alias for --output)")
def evaluate(target: tuple[str, ...], task_file: Path | None,
             output: Path | None, report_path: Path | None) -> None:
    """Run repository-task evaluations and report quality and cost metrics."""
    from .evaluation import run_evaluations

    if (output is not None and report_path is not None
            and output.resolve() != report_path.resolve()):
        raise click.UsageError(
            f"--output {output} and --report {report_path} name different "
            "paths; pass only one.")
    report_file = report_path or output
    try:
        report = run_evaluations(
            target, task_file=task_file or (
                Path(__file__).resolve().parent / "evals" / "tasks.json"))
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    # The suite kind is printed unambiguously (to stderr, so stdout stays
    # parseable JSON when no report file is given): a "workflow" suite is
    # scripted smoke tests and does not measure model intelligence.
    kind = report.get("suite_kind", "coding")
    note = report.get("suite_note") or (
        "Workflow/smoke tests (scripted provider — does not measure "
        "model intelligence)" if kind == "workflow"
        else "Real coding tasks (fail-before / pass-after fixtures)")
    click.echo(f"Suite kind: {kind} — {note}", err=True)
    rendered = json.dumps(report, indent=2)
    if report_file is not None:
        try:
            report_file.write_text(rendered + "\n", encoding="utf-8")
        except OSError as exc:
            raise click.ClickException(
                f"Cannot write report to {report_file}: {exc}") from exc
    else:
        click.echo(rendered)


@main.command("compare")
@click.option("--target", required=True,
              help="PROFILE=MODEL_ID, as in `daemon eval` "
                   "(demo=demo-scripted needs no key)")
@click.option("--tasks", "task_file", type=click.Path(exists=True, dir_okay=False,
                                                      path_type=Path),
              default=None, help="Evaluation task JSON file")
@click.option("--output", type=click.Path(dir_okay=False, path_type=Path),
              default=None, help="Write the comparison JSON to this path")
@click.option("--report", "report_path",
              type=click.Path(dir_okay=False, path_type=Path),
              default=None, help="Write the comparison JSON to this path "
              "(alias for --output)")
@click.option("--configs", default=None,
              help="Comma-separated subset of rails-on,rails-off,bare "
                   "(default: all three)")
def compare_cmd(target: str, task_file: Path | None,
                output: Path | None, report_path: Path | None,
                configs: str | None) -> None:
    """Run the same tasks under rails-on, rails-off and bare-model configs.

    One comparison JSON: per-config pass rate, total time and cost,
    rails fired, and tasks passing in one config but failing in another.
    The bare config is one direct completion with no tools — it is
    expected to score 0 on file-edit tasks; see daemon/compare.py.
    """
    from .compare import _CONFIG_ORDER, run_comparison

    if (output is not None and report_path is not None
            and output.resolve() != report_path.resolve()):
        raise click.UsageError(
            f"--output {output} and --report {report_path} name different "
            "paths; pass only one.")
    report_file = report_path or output
    chosen = tuple(part.strip() for part in
                   (configs or ",".join(_CONFIG_ORDER)).split(",")
                   if part.strip())
    try:
        report = run_comparison(
            target,
            task_file=task_file or (
                Path(__file__).resolve().parent / "evals" / "tasks.json"),
            configs=chosen)
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    rendered = json.dumps(report, indent=2)
    if report_file is not None:
        try:
            report_file.write_text(rendered + "\n", encoding="utf-8")
        except OSError as exc:
            raise click.ClickException(
                f"Cannot write report to {report_file}: {exc}") from exc
    else:
        click.echo(rendered)


def _plan_edit(plan_id: str, workspace: Path | None) -> None:
    """`daemon plan --edit <id>`: the recorded edit path.

    Opens the stored plan in the user's editor and records the
    result as a plan.edited kernel event (review round 2, R1-3).
    Requires an interactive terminal: editing is a deliberate
    user act, and a non-interactive caller cannot be the user at
    an editor — a model run scripting this command with a no-op
    EDITOR must not be able to re-record a forgery. No
    credentials are needed (require_auth=False): editing records
    an event, it never talks to a model.
    """
    from .context import build_context
    from .plans import PlanError, PlanStore, edit_plan_record

    if not os.isatty(0):
        _fail(PlanError(
            "plan editing needs an interactive terminal — run "
            "`daemon plan --edit` at a prompt, with EDITOR or "
            "VISUAL set to your editor."))
    config = Config.load(workspace)
    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, require_auth=False,
                            select_model=False)
    except DaemonError as exc:
        _fail(exc)
    try:
        record, changed = edit_plan_record(
            PlanStore(ctx.workspace), plan_id,
            run_id=ctx.session.meta.id if ctx.session is not None
            else None)
    except DaemonError as exc:
        _fail(exc)
    finally:
        ctx.close()
    if changed:
        _echo(f"plan {record.id} edited — new version recorded in the "
              f"event kernel (hash {record.hash[:12]})", color="green")
        _echo("Approve and execute it with: "
              f"daemon run --execute-plan {record.id}")
    else:
        _echo(f"plan {record.id} unchanged — it already matches the "
              f"recorded version", color="green")


@main.command()
@click.argument("goal", required=False)
@click.option("--edit", "edit_id", default=None, metavar="PLAN_ID",
              help="Edit a stored plan in $EDITOR ($VISUAL first) and "
                   "record the edit in the event kernel — the recorded "
                   "edit path. Cannot be combined with GOAL or --execute.")
@click.option("--execute", is_flag=True, help="Execute the plan after creating it")
@click.option("--yes", "assume_yes", is_flag=True)
@click.option("--provider", default=None,
              help="Credential-less built-in provider: 'demo' (scripted, "
                   "not a real model) - plans offline with no API key")
@_workspace_option
def plan(goal: str | None, execute: bool, assume_yes: bool,
         workspace: Path | None, provider: str | None = None,
         edit_id: str | None = None) -> None:
    """Create an implementation plan (and optionally execute it)."""
    if edit_id is not None:
        if goal is not None or execute:
            raise click.UsageError(
                "--edit cannot be combined with GOAL or --execute.")
        _plan_edit(edit_id, workspace)
        return
    if goal is None:
        raise click.UsageError(
            "missing argument 'GOAL' (or use --edit PLAN_ID to edit a "
            "stored plan).")
    from .context import build_context

    if provider is not None:
        if provider != "demo":
            raise click.UsageError(
                f"--provider only supports 'demo' (the scripted built-in); "
                f"use --profile for stored credentials, not '{provider}'.")
        profile = "demo"  # reserved profile id: see context.build_context
    else:
        profile = None

    config = Config.load(workspace)
    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, assume_yes=assume_yes,
                            profile_id=profile)
    except DaemonError as exc:
        _fail(exc)
    renderer = _make_renderer(config, plain=not sys.stdout.isatty())
    from .agent.planner import TaskTracker
    from .events import emit_plan_approved
    from .plans import PlanError, PlanStore, draft_plan, run_plan_tasks, verify_approved

    tracker = TaskTracker()
    store = PlanStore(ctx.workspace)

    async def _go() -> None:
        nonlocal tracker
        record = await draft_plan(ctx, goal, created_by="cli")
        tracker.load(record.plan)
        renderer.task_list(tracker)
        _echo(f"plan {record.id} saved to {store.path_for(record)} "
              f"(not executed)", color="green")
        _echo(f"Edit it with: daemon plan --edit {record.id} "
              f"(the edit is recorded in the event kernel)")
        if not execute:
            return
        # The broker gate (§2.3): --execute asks on the terminal;
        # --yes never substitutes, and a non-tty run refuses.
        approved = ctx.permissions.approve_plan(
            plan_id=record.id, goal=record.goal,
            task_count=len(record.tasks),
            files=[file for task in record.tasks for file in task.files],
            plan_hash=record.hash, tasks=list(record.tasks),
            approver=renderer.approve)
        if not approved:
            _echo("plan execution not approved — nothing ran.",
                  color="yellow")
            return
        # Kernel-anchored approval (review round 1, R1-3a): the
        # hash is recorded outside the workspace and the file is
        # re-read and checked against it before anything executes.
        seq = emit_plan_approved(ctx.session.meta.id, record.plan,
                                 via="--execute",
                                 plan_id=record.id, plan_hash=record.hash)
        if seq is None:
            raise PlanError(
                "plan approval could not be recorded in the event "
                "kernel — refusing to execute")
        record = store.load(record.id)
        verify_approved(record)
        # Fresh tracker from the verified record: the draft-time
        # tracker is stale if the file was edited before approval.
        tracker = TaskTracker()
        tracker.load(record.plan)
        runtime = ctx.build_runtime(ui=renderer,
                                    extra_context=tracker.context_block)
        done = await run_plan_tasks(runtime, tracker, renderer=renderer)
        renderer.task_list(tracker)
        if not done:
            raise SystemExit(1)

    try:
        asyncio.run(_go())
    except DaemonError as exc:
        _fail(exc)
    finally:
        ctx.close()


@main.command()
@click.option("--ref", default=None, help="Git ref to review (default: session diff)")
@_workspace_option
def review(ref: str | None, workspace: Path | None) -> None:
    """Run the reviewer subagent over the current changes."""
    from .context import build_context

    config = Config.load(workspace)
    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False)
    except DaemonError as exc:
        _fail(exc)
    renderer = _make_renderer(config, plain=not sys.stdout.isatty())

    async def _go() -> None:
        from .agent.orchestration import Orchestrator, SubagentSpec
        from .tools.git import git as git_run

        diff = ""
        if ref is not None:
            code, diff = await git_run("diff", "--no-color", ref,
                                       cwd=ctx.workspace)
        else:
            if ctx.checkpoints is not None:
                diff = "\n".join(
                    body for _, body in ctx.checkpoints.diff("latest"))
            if not diff.strip() and (ctx.workspace / ".git").exists():
                code, diff = await git_run("diff", "--no-color", "HEAD",
                                           cwd=ctx.workspace)
        if not diff.strip():
            await renderer.notice("no changes to review", level="warn")
            return
        orchestrator = Orchestrator(
            adapter_factory=lambda model: ctx.adapter_for_provider(
                model.provider), models={}, default_model=ctx.model,
            workspace=ctx.workspace, config=ctx.config)
        result = await orchestrator.run_subagent(SubagentSpec(
            role="reviewer",
            brief="Review these changes; read files as needed:\n\n"
                  + diff[:60_000]), ui=renderer)
        if not result.ok:
            await renderer.notice(f"review failed: {result.error}",
                                  level="error")

    try:
        asyncio.run(_go())
    except DaemonError as exc:
        _fail(exc)
    finally:
        ctx.close()


@main.command()
@click.argument("query", required=False)
@click.option("--theme", default=None)
@_workspace_option
def research(query: str | None, theme: str | None, workspace: Path | None) -> None:
    """Start the restricted Research agent (REPL or one-shot)."""
    if query:
        _run_research_one_shot(query, workspace)
    else:
        _launch_repl(workspace=workspace, model=None, theme=theme,
                     session_id=None, plain=False, research=True)


def _run_research_one_shot(query: str, workspace: Path | None) -> None:
    from .context import build_context
    from .research import ResearchAgent

    config = Config.load(workspace)
    try:
        ctx = build_context(workspace=workspace, config=config,
                            interactive=False, role="research")
    except DaemonError as exc:
        _fail(exc)
    renderer = _make_renderer(config, plain=not sys.stdout.isatty())
    agent = ResearchAgent(adapter=ctx.adapter, model=ctx.model,
                          workspace=ctx.workspace, config=ctx.config,
                          memory=ctx.memory, ui=renderer)
    try:
        result = asyncio.run(agent.ask(query))
    except DaemonError as exc:
        _fail(exc)
    finally:
        ctx.close()
    _echo(result.text or "(no findings)")


# ---------------------------------------------------------------------------
# design references (BITON) + build from a reference
# ---------------------------------------------------------------------------


@main.group()
def design() -> None:
    """Work with BITON design references."""


@design.command("search")
@click.argument("query", required=False)
@click.option("--platform", type=click.Choice(("iOS", "Android", "Web",
                                               "Desktop")), default=None)
@click.option("--style", type=click.Choice(("Minimal", "Brutalist",
                                            "Editorial", "Futuristic",
                                            "Corporate", "Playful")),
              default=None)
@click.option("--category", default=None, help="e.g. 'Mobile Apps'")
@click.option("--live", "live_only", is_flag=True,
              help="Only designs with a hosted live demo")
@click.option("--limit", type=int, default=10)
@click.option("--refresh", is_flag=True, help="Bypass the cached catalogue")
@click.option("--json", "as_json", is_flag=True)
def design_search_cmd(query: str | None, platform: str | None,
                      style: str | None, category: str | None,
                      live_only: bool, limit: int, refresh: bool,
                      as_json: bool) -> None:
    """Search the BITON design library."""
    from .designs import BitonClient

    try:
        matches = asyncio.run(BitonClient().search(
            query or "", platform=platform, style=style, category=category,
            live=True if live_only else None, limit=limit, refresh=refresh))
    except DaemonError as exc:
        _fail(exc)
    if as_json:
        click.echo(json.dumps([item.to_json() for item in matches], indent=2))
        return
    if not matches:
        _echo("No design matched. Broaden the query or drop a filter.",
              color="yellow")
        return
    for item in matches:
        live = "  [live demo]" if item.live_url else ""
        _echo(f"{item.slug}{live}", color="cyan")
        _echo(f"    {item.title}")
        _echo(f"    {item.summary_line()}")
        _echo(f"    {item.url}")
    _echo("read one in full: daemon design show <slug>")


@design.command("show")
@click.argument("reference")
@click.option("--refresh", is_flag=True, help="Bypass the cached catalogue")
@click.option("--json", "as_json", is_flag=True)
def design_show(reference: str, refresh: bool, as_json: bool) -> None:
    """Print the full spec and build brief of one design."""
    from .designs import BitonClient, render_brief

    try:
        item = asyncio.run(BitonClient().get(reference, refresh=refresh))
    except DaemonError as exc:
        _fail(exc)
    if as_json:
        click.echo(json.dumps(item.to_json(), indent=2))
        return
    click.echo(render_brief(item))
    _echo(f"build it: daemon build from {item.url}", color="cyan")


@main.command("build")
@click.argument("reference", nargs=-1, required=True)
@click.option("--model", "-m", default=None, help="Model id for this session")
@click.option("--theme", default=None, help="Terminal theme")
@click.option("--plain", is_flag=True, help="Plain (uncoloured) output")
@_workspace_option
def build(reference: tuple[str, ...], model: str | None, theme: str | None,
          plain: bool, workspace: Path | None) -> None:
    """Build from a design reference: daemon build from <biton-url-or-slug>."""
    from .designs import BitonClient, render_brief

    parts = list(reference)
    if len(parts) == 2 and parts[0].lower() == "from":
        ref = parts[1]
    elif len(parts) == 1:
        ref = parts[0]
    else:
        raise click.UsageError("Usage: daemon build from <biton-url-or-slug>")
    try:
        item = asyncio.run(BitonClient().get(ref))
    except DaemonError as exc:
        _fail(exc)
    click.echo(render_brief(item))
    _echo("")
    _launch_repl(workspace=workspace, model=model, theme=theme,
                 session_id=None, plain=plain,
                 initial_prompt=item.build_task())


# ---------------------------------------------------------------------------
# tools / agents / mcp / sessions / memory / config
# ---------------------------------------------------------------------------


@main.command("tools")
def tools_cmd() -> None:
    """List all built-in tools."""
    from .tools import default_registry

    renderer = _make_renderer(Config.load())
    renderer.tools_table(default_registry().tools())
    _echo("MCP server tools appear here after 'daemon mcp enable'.")


@main.command("mascot")
@click.option("--preview", "preview", is_flag=True,
              help="Preview Fork animations in the terminal.")
@click.option("--name", "name", default=None,
              help="Preview one animation by name.")
@click.option("--speed", "speed", default=1.0, type=float,
              help="Playback speed multiplier.")
@click.option("--agents", "agents", default=0, type=int,
              help="Simulate N sub-agent Fork clones.")
def mascot_cmd(preview: bool, name: str | None, speed: float,
               agents: int) -> None:
    """Fork, the DAEMON mascot: animation playground."""
    from .ui.fork_playground import run_preview
    from .ui.fork_studio import studio_names

    if not preview and not name and not agents:
        click.echo("Fork animations: " + ", ".join(studio_names()))
        click.echo("Preview: daemon mascot --preview [--name success] "
                   "[--speed 1.5] [--agents 4]")
        return
    raise SystemExit(run_preview(name, speed=speed, agents=agents))


@main.command("tokens")
@click.argument("text", required=False)
@click.option("-m", "--model", required=True, help="Model id.")
@click.option("--provider", default=None,
              help="Provider override (openai/anthropic/google/xai/"
                   "cohere/moonshot/bedrock).")
@click.option("--file", "file", default=None,
              help="Count tokens in this file instead of TEXT.")
def tokens_cmd(text: str | None, model: str, provider: str | None,
               file: str | None) -> None:
    """Exact input-token count via the provider's official API.

    Falls back to DAEMON's chars/4 estimate (labelled) when no
    official endpoint/key is available.
    """
    from .agent.context import estimate_tokens
    from .tokcount import TokenCountError, count_tokens

    content = Path(file).read_text() if file else (text or "")
    if not content:
        raise click.ClickException("Give TEXT or --file.")
    try:
        exact = asyncio.run(count_tokens(model, content,
                                         provider=provider))
    except TokenCountError as exc:
        click.echo(f"~{estimate_tokens(content)} tokens "
                   f"(estimate; exact unavailable: {exc})")
        return
    click.echo(f"{exact} tokens (exact, {model})")


@main.command("agents")
def agents_cmd() -> None:
    """List specialized subagents."""
    from .agent.prompts import subagent_role, subagent_roles

    for role in subagent_roles():
        spec = subagent_role(role) or {}
        click.secho(f"{role}", fg="cyan")
        click.echo(f"    {spec.get('prompt', '')[:160]}...")


@main.group()
def mcp() -> None:
    """Manage MCP servers."""


@mcp.command("list")
def mcp_list() -> None:
    from .mcp import McpManager

    manager = McpManager(Config.load())
    servers = manager.servers()
    if not servers:
        _echo("No MCP servers configured.", color="yellow")
        _echo("Add one: daemon mcp add <id> --command 'uvx some-server'")
        return
    for server in servers:
        state = ("trusted" if server.trusted else
                 "unreviewed" if server.enabled else "disabled")
        target = server.command or server.url or ""
        _echo(f"{server.id:<20} {server.transport:<7} {state:<11} {target}")


@mcp.command("add")
@click.argument("server_id")
@click.option("--command", default=None, help="stdio: executable to launch")
@click.option("--arg", "args", multiple=True, help="stdio: argument (repeatable)")
@click.option("--url", default=None, help="http: streamable HTTP endpoint")
@click.option("--env", "envs", multiple=True, help="K=V env entry (repeatable)")
@click.option("--header", "headers", multiple=True, help="K=V header (http)")
@click.option("--project", is_flag=True, help="Store in project config")
@click.option("--trust", is_flag=True, help="Mark trusted immediately")
def mcp_add(server_id: str, command: str | None, args: tuple[str, ...],
            url: str | None, envs: tuple[str, ...], headers: tuple[str, ...],
            project: bool, trust: bool) -> None:
    """Register an MCP server (stdio command or HTTP URL)."""
    from .mcp import McpManager, McpServerConfig

    if not command and not url:
        raise click.UsageError("Provide --command (stdio) or --url (http).")
    transport = "http" if url else "stdio"
    server = McpServerConfig(
        id=server_id, transport=transport, command=command,
        args=list(args), url=url,
        env=_parse_kv(envs), headers=_parse_kv(headers),
        trusted=trust, scope="project" if project else "user")
    config = Config.load()
    McpManager(config).add(server)
    _echo(f"Added MCP server '{server_id}' ({transport}).", color="green")
    if not trust:
        _echo("It is UNTRUSTED: review it, then 'daemon mcp enable "
              f"{server_id}' to expose its tools.", color="yellow")


@mcp.command("remove")
@click.argument("server_id")
def mcp_remove(server_id: str) -> None:
    from .mcp import McpManager

    manager = McpManager(Config.load())
    if manager.remove(server_id):
        _echo(f"Removed {server_id}", color="green")
    else:
        _echo(f"No server {server_id}", color="yellow")


@mcp.command("test")
@click.argument("server_id")
def mcp_test(server_id: str) -> None:
    from .mcp import McpManager

    async def _go() -> dict:
        return await McpManager(Config.load()).test(server_id)

    try:
        report = asyncio.run(_go())
    except DaemonError as exc:
        _fail(exc)
    _echo(f"server    {report['server']} v{report['version']}", color="green")
    _echo(f"protocol  {report['protocol']}")
    _echo(f"tools     {', '.join(report['tools']) or '(none)'}")
    _echo(f"resources {report['resources']} · prompts "
          f"{', '.join(report['prompts']) or '(none)'}")


@mcp.command("enable")
@click.argument("server_id")
@click.option("--yes", is_flag=True, help="Skip the review confirmation")
def mcp_enable(server_id: str, yes: bool) -> None:
    """Approve a reviewed server and expose its tools."""
    from .mcp import McpManager

    if not yes:
        yes = click.confirm(
            f"I reviewed MCP server '{server_id}' and trust its tools",
            default=False)
    if not yes:
        _echo("Not enabled.", color="yellow")
        return
    manager = McpManager(Config.load())
    if manager.set_trusted(server_id, True) and \
            manager.set_enabled(server_id, True):
        _echo(f"Enabled {server_id}; its tools register at startup.",
              color="green")
    else:
        _echo(f"No server {server_id}", color="yellow")


@mcp.command("disable")
@click.argument("server_id")
def mcp_disable(server_id: str) -> None:
    from .mcp import McpManager

    manager = McpManager(Config.load())
    manager.set_trusted(server_id, False)
    manager.set_enabled(server_id, False)
    _echo(f"Disabled {server_id}")


@main.group()
def sessions() -> None:
    """Manage saved sessions."""


@sessions.command("list")
def sessions_list() -> None:
    from .agent.session import Session

    metas = Session.list_sessions()
    if not metas:
        _echo("No saved sessions.")
        return
    for meta in metas:
        marker = " [interrupted]" if meta.display_status == "interrupted" \
            else ""
        _echo(f"{meta.id:<24} {meta.role:<9} {meta.title[:60]}{marker}")


@sessions.command("show")
@click.argument("session_id")
def sessions_show(session_id: str) -> None:
    from .agent.session import Session

    try:
        session = Session.load(session_id)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"session {session.meta.id} · {session.meta.role} · "
          f"{session.usage.input_tokens}/{session.usage.output_tokens} tokens")
    for message in session.messages[-20:]:
        prefix = {"user": "> ", "assistant": "< ", "system": "# "}.get(
            message.role, "  ")
        text = message.text or ", ".join(
            call.name for call in message.tool_calls) or \
            f"{len(message.tool_results)} tool result(s)"
        _echo(prefix + text.splitlines()[0][:100])


@sessions.command("delete")
@click.argument("session_id")
def sessions_delete(session_id: str) -> None:
    from .agent.session import Session

    try:
        Session.delete(session_id)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"Deleted {session_id}", color="green")


@sessions.command("resume")
@click.argument("session_id")
def sessions_resume(session_id: str) -> None:
    """Continue a session in the interactive agent."""
    _launch_repl(workspace=None, model=None, theme=None,
                 session_id=session_id, plain=False)


@main.command()
@click.argument("run_id")
def replay(run_id: str) -> None:
    """Reconstruct a run from its event log and diff it against the session store.

    Prints the projected state (message counts, checkpoint presence)
    and either "identical" or a DIVERGENT report naming the first
    mismatch. Exit 0 identical, 1 divergent, 2 no event record or
    no such session. Output is deterministic: two invocations print
    byte-identical text.
    """
    from .events import replay_report

    lines, code = replay_report(run_id)
    for line in lines:
        _echo(line)
    raise SystemExit(code)


@main.command()
@click.option("--json", "as_json", is_flag=True,
              help="Machine-readable output")
def selftest(as_json: bool) -> None:
    """Run the release gate: doctor, demo run, offline eval, repomap,
    memory, worktree, sandbox probe and (with credentials) a real
    model completion. Verdict PASS / PARTIAL / FAIL; exit 0 / 1 / 2.
    A leg that cannot run is SKIP, never PASS."""
    from .selftest import format_report, run_selftest

    report = run_selftest()
    if as_json:
        click.echo(json.dumps(report.to_json(), indent=2))
    else:
        for line in format_report(report):
            _echo(line)
    raise SystemExit(report.exit_code)


@main.command()
@click.argument("checkpoint_id", required=False)
@click.option("--list", "list_only", is_flag=True,
              help="List undoable checkpoints (event log + on-disk store)")
@click.option("--yes", "assume_yes", is_flag=True,
              help="Restore without asking")
@_workspace_option
def undo(checkpoint_id: str | None, list_only: bool, assume_yes: bool,
         workspace: Path | None) -> None:
    """Revert the last checkpoint, or a specific one.

    Undo resolves through the checkpoint.created events merged with
    the on-disk snapshot store, so checkpoints created outside a full
    run are undoable too (see `daemon undo --list`). Restoring does not create a new
    checkpoint, so there is no undo-of-undo — to go further back,
    run `daemon undo <earlier-id>`.
    """
    from .checkpoints import CheckpointManager
    from .errors import CheckpointError

    root = (workspace or Path.cwd()).resolve()
    manager = CheckpointManager(root)
    if list_only:
        indexed = manager.list_from_events()
        if not indexed:
            _echo("No checkpoints recorded for this workspace yet.")
            return
        for item in indexed:
            files = ", ".join(item["files"][:4])
            extra = (f" (+{len(item['files']) - 4} more)"
                     if len(item["files"]) > 4 else "")
            _echo(f"{item['checkpoint_id']}  {item['reason']}  "
                  f"{files}{extra}")
        return
    try:
        target = manager.resolve_undo(checkpoint_id)
    except CheckpointError as exc:
        _fail(exc)
    if not assume_yes:
        if sys.stdin.isatty():
            if not click.confirm(
                    f"Restore checkpoint {target}? Files created after "
                    f"it will be deleted."):
                _echo("Aborted.", color="yellow")
                return
        else:
            _fail(CheckpointError(
                "Refusing to restore without --yes in a non-interactive "
                "run (pass --yes to confirm)."))
    report = asyncio.run(manager.restore_report(target))
    _echo(f"Restored checkpoint {target}: {report.restored} file(s) "
          f"restored"
          + (f", {report.deleted} created file(s) deleted."
             if report.deleted else "."), color="green")


def _active_env_dir():
    """The active env's directory, or None (no env active)."""
    from .config import active_env_dir

    return active_env_dir()


def _memory_store(workspace: Path | None):
    """MemoryStore for the CLI: env-scoped while an env is active."""
    from .memory import MemoryStore

    return MemoryStore(workspace, env_dir=_active_env_dir())


@main.group()
def memory() -> None:
    """Manage persistent memory."""


@memory.command("list")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def memory_list(workspace: Path | None) -> None:

    store = _memory_store(workspace)
    entries = store.entries()
    if not entries:
        _echo("Memory is empty.")
        return
    for entry in entries[:40]:
        _echo(f"[{entry.kind:<8}] {entry.scope:<7} {entry.content[:90]}")


@memory.command("search")
@click.argument("query")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def memory_search(query: str, workspace: Path | None) -> None:

    store = _memory_store(workspace)
    for entry in store.search(query):
        _echo(f"[{entry.kind:<8}] {entry.content[:120]}")


@memory.command("clear")
@click.option("--scope", type=click.Choice(["user", "project"]), default="project")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def memory_clear(scope: str, workspace: Path | None) -> None:

    count = _memory_store(workspace).clear(scope)
    _echo(f"Cleared {count} {scope} memory entries", color="green")


@memory.command("add-verified")
@click.argument("content")
@click.option("--source", default="user",
              help="Who or what established this fact")
@click.option("--location", "source_location", default="",
              help="Where it can be checked: file:line, commit, or URL")
@click.option("--confidence", type=float, default=0.9,
              help="Confidence 0.0-1.0 (default 0.9)")
@click.option("--tag", "tags", multiple=True)
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def memory_add_verified(content: str, source: str, source_location: str,
                        confidence: float, tags: tuple[str, ...],
                        workspace: Path | None) -> None:
    """Save a verified project fact (with source and confidence)."""

    store = _memory_store(workspace)
    contradictions = store.find_contradictions(
        content, source_location=source_location)
    entry = store.add_verified(
        content, source=source, source_location=source_location,
        confidence=confidence, tags=tags)
    _echo(f"Verified fact saved [{entry.id}] "
          f"confidence {entry.confidence:.2f}", color="green")
    for old in contradictions:
        _echo(f"warning: may contradict [{old.id}] {old.content[:80]}",
              color="yellow")


@memory.command("verified")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def memory_verified(workspace: Path | None) -> None:
    """List verified facts, highest confidence first."""

    facts = _memory_store(workspace).get_verified_facts(limit=40)
    if not facts:
        _echo("No verified facts yet. Add one with "
              "`daemon memory add-verified \"...\" --location file.py:42`.")
        return
    for fact in facts:
        where = f"  @ {fact.source_location}" if fact.source_location else ""
        _echo(f"[{fact.id}] ({fact.confidence:.2f}) {fact.content[:100]}{where}")


@memory.command("invalidate")
@click.argument("entry_id")
@click.option("--reason", default="superseded",
              help="Why this entry is no longer true")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def memory_invalidate(entry_id: str, reason: str,
                      workspace: Path | None) -> None:
    """Mark a memory entry outdated (kept on disk, hidden from the agent)."""

    if _memory_store(workspace).invalidate(entry_id, reason):
        _echo(f"Invalidated {entry_id}: {reason}", color="green")
    else:
        _echo(f"No memory entry {entry_id}.", color="yellow")


@main.group()
def reflex() -> None:
    """Inspect and manage reflex entries (certified project facts)."""


def _reflex_store(workspace: Path | None):
    from .agent.reflex import ReflexStore

    return ReflexStore(workspace or Path.cwd(),
                       env_dir=_active_env_dir())


def _reflex_line(entry) -> str:
    cert = ""
    if entry.status == "certified":
        cert = f" ({entry.certification.get('method', '?')})"
    counts = (f" fires={entry.fires} follows={entry.follows} "
              f"overrides={entry.overrides}")
    return (f"[{entry.id}] {entry.status}{cert} "
            f"{entry.result.splitlines()[0][:90]}{counts}")


@reflex.command("list")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def reflex_list(workspace: Path | None) -> None:
    """List all reflex entries: certified, proposals, quarantined."""
    entries = _reflex_store(workspace).entries()
    if not entries:
        _echo("No reflex entries yet. Certified facts appear here after "
              "the agent establishes them by execution, or after you "
              "approve a proposal with `daemon reflex approve <id>`.")
        return
    for entry in entries[:40]:
        _echo(_reflex_line(entry))


@reflex.command("proposals")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def reflex_proposals(workspace: Path | None) -> None:
    """List unverified proposals (these never fire signals)."""
    entries = _reflex_store(workspace).entries(status="proposal")
    if not entries:
        _echo("No pending reflex proposals.")
        return
    for entry in entries[:40]:
        _echo(_reflex_line(entry))


@reflex.command("approve")
@click.argument("entry_id")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def reflex_approve(entry_id: str, workspace: Path | None) -> None:
    """Certify a proposal by explicit user approval."""
    if _reflex_store(workspace).approve(entry_id):
        _echo(f"Certified reflex entry {entry_id} (user approval).",
              color="green")
    else:
        _echo(f"No pending proposal {entry_id}.", color="yellow")


@reflex.command("purge")
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def reflex_purge(workspace: Path | None) -> None:
    """Delete every reflex entry for the project."""
    count = _reflex_store(workspace).clear()
    _echo(f"Purged {count} reflex entries", color="green")


@main.group()
def env() -> None:
    """Manage environments: named state bundles (config, memory, reflex).

    An env scopes runs: `daemon env use <name>` activates it, and the
    config fragment, memory and Reflex state of later runs come from
    the env until it is reset or deactivated. Credentials and sessions
    are never part of an env.
    """


@env.command("create")
@click.argument("name")
@click.option("--template", type=click.Choice(["developer", "researcher",
                                               "minimal"]),
              default="minimal", show_default=True,
              help="Starting config fragment")
def env_create(name: str, template: str) -> None:
    """Create an environment from a template."""
    from .envs import create_env

    try:
        info = create_env(name, template=template)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"Environment {info.name} created from template {template}",
          color="green")
    _echo(f"  fragment: {info.path / 'config.toml'}")
    _echo(f"  state:    {info.path / 'state'}")
    _echo(f"Activate it with: daemon env use {info.name}")


@env.command("use")
@click.argument("name", required=False)
@click.option("--none", "clear", is_flag=True,
              help="Deactivate the current environment")
def env_use(name: str | None, clear: bool) -> None:
    """Activate an environment (or --none to deactivate)."""
    from .envs import use_env

    if clear:
        use_env(None)
        _echo("No environment active.", color="green")
        return
    if name is None:
        raise click.UsageError("daemon env use <name> (or --none)")
    try:
        use_env(name)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"Active environment: {name}", color="green")


@env.command("reset")
@click.argument("name")
def env_reset(name: str) -> None:
    """Restore an environment's state to its baseline snapshot."""
    from .envs import reset_env

    try:
        restored = reset_env(name)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"Environment {name} reset to its baseline "
          f"({len(restored)} file(s) restored, hashes verified).",
          color="green")


@env.command("list")
def env_list() -> None:
    """List environments, marking the active one."""
    from .envs import list_envs

    infos = list_envs()
    if not infos:
        _echo("No environments yet. Create one with "
              "`daemon env create <name> --template developer`.")
        return
    for info in infos:
        marker = " *" if info.active else "  "
        _echo(f"{marker} {info.name:<16} {info.template:<12} "
              f"{info.created_at}")


@env.command("show")
@click.argument("name", required=False)
def env_show(name: str | None) -> None:
    """Show one environment (default: the active one)."""
    from .envs import show_env

    try:
        detail = show_env(name)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"environment: {detail['name']}"
          + (" (active)" if detail["active"] else ""))
    _echo(f"template:    {detail['template']}")
    _echo(f"created:     {detail['created_at']}")
    _echo(f"path:        {detail['path']}")
    _echo(f"fragment:    {detail['config']}")
    _echo("baseline (manifest hashes):")
    for rel, digest in sorted(detail["manifest_files"].items()):
        _echo(f"  {rel}  {digest[:12]}")
    _echo("live state files:")
    for rel in detail["state_files"]:
        _echo(f"  {rel}")


@main.group()
def config() -> None:
    """Manage configuration."""


@config.command("path")
def config_path() -> None:
    _echo(str(daemon_home() / "config.toml"))


@config.command("get")
@click.argument("dotted")
def config_get(dotted: str) -> None:
    value = Config.load().get(dotted)
    if value is None:
        _echo("(not set)")
    else:
        _echo(json.dumps(value, indent=2, default=str))


@config.command("set")
@click.argument("dotted")
@click.argument("value")
@click.option("--project", "as_project", is_flag=True)
@click.option("--workspace", "-w", type=click.Path(file_okay=False,
                                                   path_type=Path), default=None)
def config_set(dotted: str, value: str, as_project: bool,
               workspace: Path | None) -> None:
    if dotted == "active_profile" and not as_project:
        from .auth.manager import AuthManager

        try:
            manager = AuthManager(Config.load(workspace))
            profile = manager.switch(value)
            manager.close()
        except DaemonError as exc:
            _fail(exc)
        _echo(f"Active profile: {profile.id}", color="green")
        return

    cfg = Config.load(workspace)
    parsed: object
    if value.lower() in ("true", "false"):
        parsed = value.lower() == "true"
    else:
        try:
            parsed = int(value)
        except ValueError:
            try:
                parsed = float(value)
            except ValueError:
                parsed = value
    if as_project:
        cfg.set_project(workspace or Path.cwd(), dotted, parsed)
    else:
        cfg.set_user(dotted, parsed)
    _echo(f"{dotted} = {parsed!r}", color="green")


@config.command("list")
def config_list() -> None:
    cfg = Config.load()
    _echo(json.dumps(cfg.raw, indent=2, default=str))


# ---------------------------------------------------------------------------
# doctor / version
# ---------------------------------------------------------------------------


@main.command()
@click.option("--net", is_flag=True, help="Test model listing with the active profile (all if none active)")
@click.option("--fix", is_flag=True, help="Attempt safe repairs")
@_workspace_option
def doctor(net: bool, fix: bool, workspace: Path | None) -> None:
    """Diagnose the installation and environment."""
    from .doctor import run_doctor

    config = Config.load(workspace or Path.cwd())
    report = run_doctor(config, workspace or Path.cwd(), network=net, fix=fix)
    colours = {"ok": "green", "warn": "yellow", "fail": "red", "info": "cyan"}
    icons = {"ok": "[ok]", "warn": "[!!]", "fail": "[XX]", "info": "[--]"}
    for status, check, detail in report.rows:
        click.secho(f"{icons[status]:<6} {check:<22}", fg=colours[status], nl=False)
        click.echo(f" {detail}" if detail else "")
    summary = (f"{len(report.rows)} checks: "
               f"{report.rows and sum(1 for s, _, _ in report.rows if s == 'ok')} ok, "
               f"{report.warnings} warnings, {report.failures} failures")
    click.echo(summary)
    sys.exit(1 if report.failures else 0)


@main.command()
@click.option("--verbose", is_flag=True)
def version(verbose: bool) -> None:
    """Show version information."""
    from .providers.registry import AdapterRegistry

    _echo(f"daemon {__version__} (Python {sys.version.split()[0]})")
    if verbose:
        from .providers.catalog import PROVIDERS

        _echo(f"protocols: {', '.join(AdapterRegistry.protocols())}")
        _echo(f"providers catalogued: {len(PROVIDERS)}")
        _echo(f"home: {daemon_home()}")


# ---------------------------------------------------------------------------
# worktree / repomap / optimize (Tier 1)
# ---------------------------------------------------------------------------


def _find_worktree(manager, workspace: Path, target: str):
    """Resolve a daemon worktree by path, slug, or branch."""
    for info in manager.list_worktrees(workspace):
        if target in (str(info.path), info.slug, info.branch):
            return info
    return None


@main.group()
def worktree() -> None:
    """Manage per-task git worktrees (.daemon/worktrees/)."""


@worktree.command("create")
@click.argument("slug")
@click.option("--base", "base_ref", default=None,
              help="Base git ref (default: HEAD)")
@_workspace_option
def worktree_create(slug: str, base_ref: str | None,
                    workspace: Path | None) -> None:
    """Create an isolated worktree for SLUG on a daemon/ branch."""
    from .worktree import WorktreeManager

    ws = (workspace or Path.cwd()).resolve()
    try:
        info = WorktreeManager().create(ws, slug, base_ref=base_ref)
    except DaemonError as exc:
        _fail(exc)
    _echo(f"worktree {info.path}", color="green")
    _echo(f"branch   {info.branch} (from {info.base_ref[:12]})")
    _echo(f"Run there with: daemon run --worktree \"<task>\" -w {ws}")


@worktree.command("list")
@_workspace_option
def worktree_list(workspace: Path | None) -> None:
    """List daemon-managed worktrees for this repository."""
    from .worktree import WorktreeManager

    ws = (workspace or Path.cwd()).resolve()
    infos = WorktreeManager().list_worktrees(ws)
    if not infos:
        _echo("No daemon worktrees.")
        return
    for info in infos:
        _echo(f"{info.branch:<40} {info.path}")


@worktree.command("status")
@click.argument("target")
@_workspace_option
def worktree_status(target: str, workspace: Path | None) -> None:
    """Show changes in the worktree named by slug, branch, or path."""
    from .worktree import WorktreeManager

    ws = (workspace or Path.cwd()).resolve()
    manager = WorktreeManager()
    info = _find_worktree(manager, ws, target)
    if info is None:
        _echo(f"No daemon worktree matches {target!r}.", color="yellow")
        return
    status = manager.status(ws, info)
    _echo(f"{info.branch} - {status['changed_files']} changed file(s)")
    for line in status["status_lines"]:
        _echo(f"  {line}")
    if status["diff_stat"]:
        _echo(status["diff_stat"])


@worktree.command("remove")
@click.argument("target")
@click.option("--force", is_flag=True,
              help="Remove even when dirty, and delete the branch")
@_workspace_option
def worktree_remove(target: str, force: bool,
                    workspace: Path | None) -> None:
    """Remove the worktree named by slug, branch, or path."""
    from .worktree import WorktreeManager

    ws = (workspace or Path.cwd()).resolve()
    manager = WorktreeManager()
    info = _find_worktree(manager, ws, target)
    if info is None:
        _echo(f"No daemon worktree matches {target!r}.", color="yellow")
        return
    try:
        removed = manager.remove(ws, info, force=force)
    except DaemonError as exc:
        _fail(exc)
    if removed:
        tail = (f" and deleted branch {info.branch}" if force
                else f" (branch {info.branch} kept)")
        _echo(f"Removed {info.path}{tail}", color="green")
    else:
        _echo("Already gone.")


@main.command("repomap")
@click.argument("task", required=False, default="")
@click.option("--budget", type=int, default=1024,
              help="Token budget for the map")
@click.option("--scores", is_flag=True,
              help="Show ranked files with scores and reasons")
@_workspace_option
def repomap_cmd(task: str, budget: int, scores: bool,
                workspace: Path | None) -> None:
    """Print the ranked repo map for a task (most relevant files first)."""
    from .agent.repomap import RepoMap

    ws = (workspace or Path.cwd()).resolve()
    repo_map = RepoMap(ws)
    if scores:
        for ranked in repo_map.rank(task):
            _echo(f"{ranked.score:7.1f}  {ranked.path}")
            for reason in ranked.reasons:
                _echo(f"         - {reason}")
    else:
        _echo(repo_map.render(task, token_budget=budget))


@main.group()
def optimize() -> None:
    """Optimization reports: per-session token and tool savings."""


@optimize.command("list")
@_workspace_option
def optimize_list(workspace: Path | None) -> None:
    """List saved optimization reports for this workspace."""
    from .agent.reporting import list_reports

    ws = (workspace or Path.cwd()).resolve()
    reports = list_reports(ws)
    if not reports:
        _echo("No optimization reports yet "
              "(one is written after each agent run).")
        return
    for report in reports:
        _echo(f"{report.session_id:<24} {(report.model or '?'):<24} "
              f"saved {report.total_tokens_saved} tok - "
              f"{report.total_tool_calls} tools")


@optimize.command("show")
@click.argument("session_id")
@_workspace_option
def optimize_show(session_id: str, workspace: Path | None) -> None:
    """Show one session's optimization report."""
    from .agent.reporting import load_report

    ws = (workspace or Path.cwd()).resolve()
    report = load_report(ws, session_id)
    if report is None:
        _echo(f"No report for session {session_id}.", color="yellow")
        return
    _echo(report.summary())


@optimize.command("compare")
@click.argument("baseline_id")
@click.argument("candidate_id")
@_workspace_option
def optimize_compare(baseline_id: str, candidate_id: str,
                     workspace: Path | None) -> None:
    """Compare two session reports (e.g. optimization off vs on)."""
    from .agent.reporting import compare_reports, load_report

    ws = (workspace or Path.cwd()).resolve()
    baseline = load_report(ws, baseline_id)
    candidate = load_report(ws, candidate_id)
    if baseline is None or candidate is None:
        missing = baseline_id if baseline is None else candidate_id
        _echo(f"No report for session {missing}.", color="yellow")
        return
    _echo(compare_reports(baseline, candidate))


def _parse_kv(pairs: tuple[str, ...]) -> dict[str, str]:
    result: dict[str, str] = {}
    for pair in pairs:
        if "=" in pair:
            key, value = pair.split("=", 1)
            result[key] = value
    return result


def cli_main() -> None:
    """Entry point with global error handling."""
    try:
        main(prog_name="daemon")
    except DaemonError as exc:
        _fail(exc)
    except KeyboardInterrupt:
        click.secho("\ninterrupted", fg="yellow", err=True)
        sys.exit(130)


if __name__ == "__main__":
    cli_main()
