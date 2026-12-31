"""`daemon doctor`: diagnose installation, environment, providers, models,
tools and project integration. Optionally verify network reachability."""

from __future__ import annotations

import asyncio
import importlib.metadata
import importlib.util
import platform
import shutil
import sys
from pathlib import Path

from .config import Config, daemon_home
from .errors import DaemonError
from .log import get_logger

_logger = get_logger("doctor")

_OK, _WARN, _FAIL, _INFO = "ok", "warn", "fail", "info"


def _distribution_version(module: str) -> str:
    """Installed version of a dependency via importlib.metadata."""
    try:
        return importlib.metadata.version(module)
    except importlib.metadata.PackageNotFoundError:
        return "?"


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []  # status, check, detail

    def add(self, status: str, check: str, detail: str = "") -> None:
        self.rows.append((status, check, detail))

    @property
    def failures(self) -> int:
        return sum(1 for status, _, _ in self.rows if status == _FAIL)

    @property
    def warnings(self) -> int:
        return sum(1 for status, _, _ in self.rows if status == _WARN)


def run_doctor(config: Config, workspace: Path, *,
               network: bool = False, fix: bool = False) -> Report:
    report = Report()
    _check_python(report)
    paths = [str(path) for path in (config.user_path, config.project_path)
             if path and path.is_file()]
    report.add(_OK if paths else _INFO, "config",
               "parsed " + ", ".join(paths) if paths else "no user/project file, defaults available")
    _check_terminal(report)
    _check_home(report, fix)
    _check_audit_log(report)
    _check_dependencies(report)
    _check_vault(report)
    _check_profiles(report)
    _check_demo_provider(report)
    _check_models(report)
    _check_sandbox(report, config)
    _check_git(report)
    _check_shell(report)
    _check_devtools(report)
    _check_project(report, workspace)
    _check_mcp(report, config)
    if network:
        _check_network(report, config)
    return report


def _check_python(report: Report) -> None:
    version = sys.version_info
    detail = f"Python {platform.python_version()} on {platform.system()} " \
             f"{platform.release()} ({platform.machine()})"
    if version >= (3, 11):
        report.add(_OK, "python", detail)
    else:
        report.add(_FAIL, "python",
                   f"{detail} - Daemon requires Python 3.11 or newer")


def _check_terminal(report: Report) -> None:
    import os

    if os.environ.get("NO_COLOR"):
        report.add(_INFO, "terminal", "NO_COLOR set - plain output mode")
    elif sys.stdout.isatty():
        report.add(_OK, "terminal", "interactive colour terminal detected")
    else:
        report.add(_INFO, "terminal", "non-TTY output (piping?)")


def _check_home(report: Report, fix: bool) -> Path:
    home = daemon_home()
    try:
        home.mkdir(parents=True, exist_ok=True)
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(dir=home) as probe:
            probe.write(b"ok")
        report.add(_OK, "daemon home", str(home))
    except OSError as exc:
        report.add(_FAIL, "daemon home",
                   f"{home} is not writable: {exc}"
                   + ("; set DAEMON_HOME to a writable path" if not fix else ""))
    return home


def _check_audit_log(report: Report) -> None:
    # The broker's audit trail must never fail silently (v0.5.0 §3):
    # if the audit log cannot be opened, doctor FAILS loudly here
    # instead of runs quietly losing every permission decision.
    from .log import audit_status

    log_path = daemon_home() / "logs" / "audit.log"
    ok, error = audit_status()
    if not ok:
        report.add(_FAIL, "audit log",
                   f"not recording: {error} - permission decisions "
                   f"are NOT being written to {log_path}")
        return
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8"):
            pass
    except OSError as exc:
        report.add(_FAIL, "audit log",
                   f"cannot open {log_path}: {exc} - permission "
                   "decisions would NOT be recorded")
        return
    report.add(_OK, "audit log", str(log_path))


def _check_dependencies(report: Report) -> None:
    required = {"click": "8.1", "rich": "13.7", "httpx": "0.27"}
    for module, minimum in required.items():
        # importlib.metadata works for every installed distribution and
        # avoids the deprecated Click __version__ attribute.
        if importlib.util.find_spec(module) is None:
            report.add(_FAIL, f"dependency {module}",
                       f"missing - pip install '{module}>={minimum}'")
            continue
        report.add(_OK, f"dependency {module}",
                   _distribution_version(module))
    optional = {
        "keyring": "OS keychain storage",
        "cryptography": "AES-256-GCM encrypted vault",
        "prompt_toolkit": "richer interactive input",
    }
    for module, purpose in optional.items():
        if _module_available(module):
            report.add(_OK, f"optional {module}", purpose)
        else:
            report.add(_WARN, f"optional {module}",
                       f"not installed - enables {purpose} "
                       f"(pip install 'daemon-agent[{module.split('_')[0]}]')")


def _module_available(name: str) -> bool:
    from importlib.util import find_spec

    try:
        return find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _check_vault(report: Report) -> None:
    import os

    forced = os.environ.get("DAEMON_VAULT_BACKEND")
    try:
        from .auth.vault import open_vault

        vault = open_vault(daemon_home())
        level = vault.security_level
        if vault.warning:
            report.add(_WARN, "credential storage",
                       f"{level} - {vault.warning}")
        else:
            report.add(_OK, "credential storage", level)
        if forced:
            report.add(_INFO, "credential storage",
                       f"forced via DAEMON_VAULT_BACKEND={forced}")
        vault.close()
    except DaemonError as exc:
        report.add(_FAIL, "credential storage", str(exc))


def _check_profiles(report: Report) -> None:
    try:
        from .auth.manager import AuthManager

        auth = AuthManager()
        profiles = auth.store.profiles()
        active = auth.store.active()
        for profile in profiles:
            marker = " [active]" if active and profile.id == active.id else ""
            report.add(_INFO, f"profile {profile.provider}",
                       f"{profile.id}{marker} · auth unverified (daemon doctor --net)")
        if not profiles:
            report.add(_WARN, "profiles",
                       "none configured - run 'daemon auth add'")
        auth.close()
    except DaemonError as exc:
        report.add(_WARN, "profiles", f"credential store issue: {exc}")


def _check_demo_provider(report: Report) -> None:
    # The demo provider is scripted, not a model - doctor says so plainly
    # so its availability is never mistaken for a configured provider.
    report.add(_INFO, "demo provider",
               "built-in SCRIPTED demo available offline ('daemon demo') "
               "- not a real model, no API key, no network")


def _check_sandbox(report: Report, config: Config) -> None:
    # Shell sandbox status, reported either way (v0.5.0 §5) - and
    # never faked: an enabled-but-unavailable sandbox is a warning
    # that commands run unsandboxed, not a green tick.
    from .sandbox import sandbox_status
    from .sandbox_backends import select_backend

    status = sandbox_status(config)
    if status.level == "off":
        report.add(_INFO, "shell sandbox",
                   "off (sandbox.shell=false, unsandboxed)")
    elif status.level == "full":
        report.add(_OK, "shell sandbox",
                   "enabled - bubblewrap filesystem + network "
                   "namespace isolation (probed working)")
    elif status.level == "filesystem":
        report.add(_WARN, "shell sandbox",
                   f"enabled - filesystem isolation ONLY: "
                   f"{status.reason}")
    else:
        report.add(_WARN, "shell sandbox",
                   f"enabled but UNAVAILABLE: {status.reason}")
    # The §2.6 backend selection (what the selftest probe uses):
    # container when available -> bwrap -> none.
    backend = select_backend(config)
    if backend is None:
        report.add(_INFO, "sandbox backend",
                   "none available on this host (selftest sandbox "
                   "leg will SKIP)")
    else:
        _ok, detail = backend.probe()
        report.add(_INFO, "sandbox backend",
                   f"{backend.name} selected - {detail}")
    # P0-1: the fail-closed shell policy, as the agent will actually
    # experience it (same helper as startup and the shell tool).
    from .sandbox import resolve_shell_policy
    from .security import classifier_mode

    policy = resolve_shell_policy(config)
    if policy.no_shell:
        report.add(_INFO, "shell tool",
                   "disabled (--no-shell) - shell commands refuse "
                   "cleanly")
    elif not policy.shell_enabled:
        report.add(_WARN, "shell tool",
                   f"disabled - {policy.reason}; pass "
                   "--allow-unsandboxed-shell or set "
                   "DAEMON_ALLOW_UNSANDBOXED=1 to run unsandboxed, "
                   "or --no-shell to disable the shell tool")
    elif policy.sandbox_requested and policy.backend_available:
        report.add(_OK, "shell tool",
                   f"enabled - sandboxed via {policy.backend_name} "
                   f"({policy.sandbox_level} isolation)")
    else:
        report.add(_INFO, "shell tool",
                   "enabled - unsandboxed by explicit override" if policy.sandbox_requested
                   else "enabled - unsandboxed (sandbox.shell=false)")
    report.add(_INFO, "command classifier",
               f"{classifier_mode()} - unknown commands are treated "
               "as ask (fail closed)")


def _check_models(report: Report) -> None:
    try:
        from .auth.manager import AuthManager
        from .models import ModelRegistry

        auth = AuthManager()
        active = auth.store.active()
        if active is None:
            auth.close()
            return
        registry = ModelRegistry(daemon_home())
        models = registry.cached(active.id)
        if models:
            caps = sum(1 for model in models
                       if model.capabilities.tool_calling is not None)
            report.add(_OK, "models",
                       f"{len(models)} cached for {active.id} "
                       f"({caps} with known capabilities)")
        else:
            report.add(_INFO, "models",
                       f"none cached for {active.id} - run "
                       f"'daemon models list' (needs network)")
        auth.close()
    except DaemonError as exc:
        report.add(_WARN, "models", str(exc))


def _check_git(report: Report) -> None:
    path = shutil.which("git")
    if not path:
        report.add(_WARN, "git", "not installed - git tools disabled")
        return
    import subprocess

    version = subprocess.run([path, "--version"], capture_output=True,
                             text=True).stdout.strip()
    report.add(_OK, "git", version)


def _check_shell(report: Report) -> None:
    if sys.platform.startswith("win"):
        for executable in ("pwsh", "powershell"):
            if shutil.which(executable):
                report.add(_OK, "shell", f"{executable} detected")
                return
        report.add(_WARN, "shell", "no PowerShell found; cmd.exe fallback")
    else:
        for shell in ("/bin/bash", "/bin/sh"):
            if Path(shell).exists():
                report.add(_OK, "shell", shell)
                return
        report.add(_FAIL, "shell", "neither bash nor sh found")


def _check_devtools(report: Report) -> None:
    tools = {"ruff": "lint+format", "black": "format", "mypy": "types",
             "prettier": "js/ts format", "pytest": "test runner",
             "node": "js runtime", "go": "go toolchain", "cargo": "rust"}
    found = []
    for tool in tools:
        if shutil.which(tool):
            found.append(tool)
    if found:
        report.add(_OK, "dev tools", ", ".join(found))
    else:
        report.add(_INFO, "dev tools",
                   "none of ruff/black/mypy/prettier/pytest found - "
                   "diagnostics and formatting stay limited")


def _check_project(report: Report, workspace: Path) -> None:
    if not workspace.exists():
        report.add(_FAIL, "workspace", f"{workspace} does not exist")
        return
    try:
        from .project import ProjectIndex

        index = ProjectIndex(workspace)
        index.build()
        report.add(_OK, "workspace",
                   f"{len(index.data.get('files') or {})} files indexed · " +
                   ", ".join(f"{name} {count}"
                             for name, count in
                             list((index.data.get("languages") or {}).items())
                             [:3]))
    except OSError as exc:
        report.add(_WARN, "workspace", f"index failed: {exc}")


def _check_mcp(report: Report, config: Config) -> None:
    servers = config.get("mcp.servers") or {}
    if not servers:
        report.add(_INFO, "mcp", "no servers configured")
        return
    if not isinstance(servers, dict):
        report.add(_FAIL, "mcp", "expected a table of servers")
        return
    for server_id, entry in servers.items():
        if not isinstance(entry, dict):
            report.add(_FAIL, f"mcp {server_id}", "invalid server table")
            continue
        trusted = "trusted" if entry.get("trusted") is True else "UNREVIEWED"
        enabled = "enabled" if entry.get("enabled", True) else "disabled"
        report.add(_INFO if trusted == "trusted" else _WARN,
                   f"mcp {server_id}",
                   f"{entry.get('transport')} · {enabled} · {trusted} · "
                   f"not connected (daemon mcp test {server_id})")


def _check_network(report: Report, config: Config) -> None:
    """Probe model discovery only. Never send an inference request or echo endpoint data."""
    from .auth.manager import AuthManager
    from .providers.catalog import provider_by_id
    from .providers.registry import custom_descriptor

    try:
        auth = AuthManager(config)
    except DaemonError:
        report.add(_FAIL, "provider auth", "could not open credential store")
        return
    try:
        active = auth.store.active()
        for profile in [active] if active else auth.store.profiles():
            check = f"model listing {profile.provider}"
            try:
                descriptor = provider_by_id(profile.provider) or custom_descriptor(
                    "Custom", profile.endpoint or "")
                key = auth.store.resolve_key(profile)
                if descriptor.requires_key and not key:
                    report.add(_FAIL, check, "missing credential · daemon auth add")
                    continue
                adapter = auth.registry.create(
                    descriptor, api_key=key, endpoint=profile.endpoint, config=config)

                async def probe():
                    try:
                        return await asyncio.wait_for(adapter.verify(), timeout=10)
                    finally:
                        await adapter.close()

                models = asyncio.run(probe())
                report.add(_OK if models else _WARN, check,
                           f"{len(models)} models returned · inference access untested")
            except Exception:
                report.add(_FAIL, check, "model discovery failed · daemon auth test")
    finally:
        auth.close()
