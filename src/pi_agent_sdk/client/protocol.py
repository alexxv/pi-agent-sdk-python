"""Single reader-loop protocol router.

Pi's RPC stdout interleaves three kinds of frames (`docs/rpc.md`):
- `{"type": "response", "id"?, "command", "success", ...}` -- correlated to a
  command by `id`.
- `{"type": "extension_ui_request", ...}` -- dispatched to the configured
  `ExtensionUIHandler`; dialog methods get a reply written back to stdin.
- anything else -- an `AgentSessionEvent` (`agent_start`, `message_update`, ...).

One background task reads the transport and fans out to whichever of these
three a given frame is, mirroring the internal `Query` pattern in
`claude-agent-sdk-python` (one reader, multiple consumers: pending-response
futures + an event queue).
"""

from __future__ import annotations

import asyncio
import itertools
import uuid
from typing import Any, AsyncIterator

from pi_agent_sdk.client.extension_ui import ExtensionUIHandler, NullExtensionUIHandler, dispatch_extension_ui_request
from pi_agent_sdk.errors import PiConnectionError, PiProcessExitedError
from pi_agent_sdk.transport import Transport

_SENTINEL: dict[str, Any] = {"__pi_agent_sdk_closed__": True}


class ProtocolRouter:
    def __init__(
        self,
        transport: Transport,
        extension_ui_handler: ExtensionUIHandler | None = None,
    ) -> None:
        self._transport = transport
        self._extension_ui_handler = extension_ui_handler or NullExtensionUIHandler()
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._reader_task: asyncio.Task[None] | None = None
        self._closed = False
        self._close_exc: Exception | None = None
        self._id_counter = itertools.count(1)

    def new_id(self, prefix: str = "req") -> str:
        return f"{prefix}-{next(self._id_counter)}-{uuid.uuid4().hex[:8]}"

    def start(self) -> None:
        self._reader_task = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        try:
            async for frame in self._transport.read_messages():
                await self._handle_frame(frame)
        except Exception as exc:  # noqa: BLE001 - deliberately broad: must not crash silently
            self._close_exc = exc
        finally:
            self._fail_all_pending(self._close_exc or PiConnectionError("pi process stream ended"))
            await self._events.put(_SENTINEL)

    async def _handle_frame(self, frame: dict[str, Any]) -> None:
        frame_type = frame.get("type")

        if frame_type == "response":
            frame_id = frame.get("id")
            future = self._pending.pop(frame_id, None) if frame_id is not None else None
            if future is not None and not future.done():
                future.set_result(frame)
                return
            # No id (or no matching pending request): still surface it as an
            # event so nothing is silently dropped, rather than raising.
            await self._events.put(frame)
            return

        if frame_type == "extension_ui_request":
            response = await dispatch_extension_ui_request(self._extension_ui_handler, frame)
            if response is not None:
                await self._transport.write(response)
            return

        await self._events.put(frame)

    def _fail_all_pending(self, exc: Exception) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(exc)
        self._pending.clear()

    async def send_command(self, command: dict[str, Any], *, timeout: float | None = None) -> dict[str, Any]:
        if self._closed:
            raise PiConnectionError("protocol router is closed")
        command_id = command.get("id") or self.new_id()
        command = {**command, "id": command_id}
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[command_id] = future
        await self._transport.write(command)
        if timeout is None:
            return await future
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            self._pending.pop(command_id, None)
            raise

    async def events(self) -> AsyncIterator[dict[str, Any]]:
        """Yield event frames in arrival order.

        Backed by a single shared queue -- only one active consumer is
        supported at a time (the same constraint `claude-agent-sdk-python`
        has). `PiSession.subscribe()`/`receive_response()` share one
        underlying call to this generator rather than each calling it
        independently.
        """
        while True:
            frame = await self._events.get()
            if frame is _SENTINEL:
                if self._close_exc is not None and not isinstance(self._close_exc, PiProcessExitedError):
                    raise self._close_exc
                return
            yield frame

    async def close(self) -> None:
        self._closed = True
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._fail_all_pending(PiConnectionError("protocol router closed"))
