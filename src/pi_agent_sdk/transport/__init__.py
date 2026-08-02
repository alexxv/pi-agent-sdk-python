"""Transport abstraction: how the SDK talks to a running `pi --mode rpc` process.

Mirrors claude-agent-sdk-python's `Transport` ABC shape so the rest of the
client code doesn't need to know whether it's talking to a local subprocess,
a sandboxed/containerized one, or (in principle) something else entirely.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class Transport(ABC):
    @abstractmethod
    async def connect(self) -> None:
        """Start the underlying process/connection."""

    @abstractmethod
    async def write(self, data: dict[str, Any]) -> None:
        """Send one JSON command object."""

    @abstractmethod
    def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        """Yield decoded JSON objects (responses, events, extension_ui_request) as they arrive."""

    @abstractmethod
    async def close(self) -> None:
        """Terminate the connection/process and release resources."""

    @abstractmethod
    def is_ready(self) -> bool:
        """Whether the transport is connected and able to accept writes."""

    @abstractmethod
    async def end_input(self) -> None:
        """Close the write side (stdin) without tearing down the whole transport."""
