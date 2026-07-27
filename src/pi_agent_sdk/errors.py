"""Exception types raised by pi_agent_sdk."""

from __future__ import annotations


class PiSDKError(Exception):
    """Base class for all pi_agent_sdk errors."""


class PiConnectionError(PiSDKError):
    """Raised when the transport cannot connect to (or loses) the `pi` subprocess."""


class PiCommandError(PiSDKError):
    """Raised when an RPC command receives a `{"success": false}` response.

    Mirrors the shape of Pi's own error responses: `{"command": ..., "error": ...}`.
    """

    def __init__(self, command: str, error: str) -> None:
        self.command = command
        self.error = error
        super().__init__(f"pi RPC command {command!r} failed: {error}")


class PiProcessExitedError(PiSDKError):
    """Raised when the `pi` subprocess exits unexpectedly (surfaces captured stderr)."""

    def __init__(self, returncode: int | None, stderr: str) -> None:
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"pi process exited unexpectedly (code={returncode}): {stderr}")


class PiTimeoutError(PiSDKError):
    """Raised when waiting for a correlated response or event times out."""
