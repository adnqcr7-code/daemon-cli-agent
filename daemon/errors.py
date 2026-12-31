"""Error hierarchy and process exit codes for Daemon.

Every user-facing failure should surface as a DaemonError subclass so the CLI
can print a clean message (never a raw traceback, never a secret) and exit
with a meaningful code.
"""

from __future__ import annotations


class DaemonError(Exception):
    """Base class for all expected Daemon failures."""

    exit_code = 1

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


class ConfigError(DaemonError):
    """Configuration is missing, unreadable or invalid."""

    exit_code = 2

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message, hint=hint or "Check the file shown, or locate it with daemon config path.")


class AuthError(DaemonError):
    """Credential problems: missing, invalid, revoked or ambiguous."""

    exit_code = 3


class ProviderError(DaemonError):
    """A provider API request failed after retries (or was rejected)."""

    exit_code = 4

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        status: int | None = None,
        retryable: bool = False,
        hint: str | None = None,
    ) -> None:
        if status in (401, 403):
            message = f"Provider rejected credentials or access (HTTP {status})."
            hint = "Check the active profile with daemon auth test."
        elif status == 429 and "quota" not in (hint or "").lower():
            hint = "Wait for the rate limit to reset or choose another model with daemon models list."
        elif status is None and retryable and not hint:
            hint = "Check connectivity and provider response with daemon doctor --net."
        super().__init__(message, hint=hint)
        self.provider = provider
        self.status = status
        self.retryable = retryable


class ModelError(DaemonError):
    """Model selection / capability problems."""

    exit_code = 5


class ToolError(DaemonError):
    """A tool rejected its input or failed while executing."""

    exit_code = 6


class PathEscapeError(ToolError):
    """A tool was asked to operate outside the trusted workspace."""


class PermissionDenied(DaemonError):
    """The permission engine (or the user) refused an action."""

    exit_code = 7


class SessionError(DaemonError):
    """Session persistence problems."""

    exit_code = 8


class McpError(DaemonError):
    """MCP server connectivity / protocol problems."""

    exit_code = 9


class DesignError(DaemonError):
    """A design reference could not be fetched or resolved."""

    exit_code = 11


class CheckpointError(DaemonError):
    """Checkpoint creation or restore failed."""


class SandboxError(DaemonError):
    """The sandbox backend refused or failed."""


class UsageLimitExceeded(DaemonError):
    """A configured token / cost ceiling was hit. Never silent."""

    exit_code = 10


class Interrupted(DaemonError):
    """The user or the system cancelled the current operation."""

    exit_code = 130
