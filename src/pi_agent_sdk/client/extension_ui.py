"""Handlers for Pi's "extension UI" dialog sub-protocol.

Per `docs/rpc.md`: extensions can request user interaction via
`ctx.ui.select()`/`confirm()`/`input()`/`editor()` (blocking: emit an
`extension_ui_request` on stdout and wait for a matching
`extension_ui_response` on stdin) or fire-and-forget methods (`notify`,
`setStatus`, `setWidget`, `setTitle`, `set_editor_text`: emit a request but
expect no response).

If a dialog request includes a server-side `timeout`, Pi auto-resolves with
a default value when it expires -- clients don't have to enforce their own
timeout to stay safe, but `CallbackExtensionUIHandler` respects it anyway as
a courtesy so a slow callback doesn't block longer than the caller intended.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Protocol, TypeVar, runtime_checkable

T = TypeVar("T")

NotifyType = Literal["info", "warning", "error"]
WidgetPlacement = Literal["aboveEditor", "belowEditor"]


@runtime_checkable
class ExtensionUIHandler(Protocol):
    """Implement this to answer Pi extensions' interactive UI requests.

    All methods are async. Dialog methods (`select`/`confirm`/`input`/
    `editor`) return the value to send back; returning `None` (or raising)
    is translated to a `cancelled: true` response. Fire-and-forget methods
    return nothing.
    """

    async def select(self, title: str, options: list[str], timeout_ms: int | None) -> str | None: ...

    async def confirm(self, title: str, message: str | None, timeout_ms: int | None) -> bool: ...

    async def input(self, title: str, placeholder: str | None, timeout_ms: int | None) -> str | None: ...

    async def editor(self, title: str, prefill: str | None, timeout_ms: int | None) -> str | None: ...

    async def notify(self, message: str, notify_type: NotifyType) -> None: ...

    async def set_status(self, status_key: str, status_text: str | None) -> None: ...

    async def set_widget(
        self, widget_key: str, widget_lines: list[str] | None, placement: WidgetPlacement
    ) -> None: ...

    async def set_title(self, title: str) -> None: ...

    async def set_editor_text(self, text: str) -> None: ...


class NullExtensionUIHandler:
    """Default handler: auto-cancels every dialog, no-ops every notification.

    Safe for headless use -- a caller that never touches extension UI will
    never block on stdin it has no intention of writing to.
    """

    async def select(self, title: str, options: list[str], timeout_ms: int | None) -> str | None:
        return None

    async def confirm(self, title: str, message: str | None, timeout_ms: int | None) -> bool:
        return False

    async def input(self, title: str, placeholder: str | None, timeout_ms: int | None) -> str | None:
        return None

    async def editor(self, title: str, prefill: str | None, timeout_ms: int | None) -> str | None:
        return None

    async def notify(self, message: str, notify_type: NotifyType) -> None:
        return None

    async def set_status(self, status_key: str, status_text: str | None) -> None:
        return None

    async def set_widget(
        self, widget_key: str, widget_lines: list[str] | None, placement: WidgetPlacement
    ) -> None:
        return None

    async def set_title(self, title: str) -> None:
        return None

    async def set_editor_text(self, text: str) -> None:
        return None


class CallbackExtensionUIHandler:
    """Wraps plain sync/async callables for the common case of not needing a full class.

    Any omitted callback falls back to `NullExtensionUIHandler`'s behavior.
    """

    def __init__(
        self,
        *,
        select: Callable[[str, list[str], int | None], Any] | None = None,
        confirm: Callable[[str, str | None, int | None], Any] | None = None,
        input: Callable[[str, str | None, int | None], Any] | None = None,
        editor: Callable[[str, str | None, int | None], Any] | None = None,
        notify: Callable[[str, NotifyType], Any] | None = None,
        set_status: Callable[[str, str | None], Any] | None = None,
        set_widget: Callable[[str, list[str] | None, WidgetPlacement], Any] | None = None,
        set_title: Callable[[str], Any] | None = None,
        set_editor_text: Callable[[str], Any] | None = None,
    ) -> None:
        self._select = select
        self._confirm = confirm
        self._input = input
        self._editor = editor
        self._notify = notify
        self._set_status = set_status
        self._set_widget = set_widget
        self._set_title = set_title
        self._set_editor_text = set_editor_text

    @staticmethod
    async def _call(fn: Callable[..., Any] | None, *args: Any, default: Any = None) -> Any:
        if fn is None:
            return default
        result = fn(*args)
        if isinstance(result, Awaitable):
            return await result
        return result

    async def _with_timeout(self, coro: Awaitable[T], timeout_ms: int | None, default: T) -> T:
        if timeout_ms is None:
            return await coro
        try:
            return await asyncio.wait_for(coro, timeout=timeout_ms / 1000)
        except TimeoutError:
            return default

    async def select(self, title: str, options: list[str], timeout_ms: int | None) -> str | None:
        return await self._with_timeout(
            self._call(self._select, title, options, timeout_ms), timeout_ms, None
        )

    async def confirm(self, title: str, message: str | None, timeout_ms: int | None) -> bool:
        return bool(
            await self._with_timeout(
                self._call(self._confirm, title, message, timeout_ms, default=False), timeout_ms, False
            )
        )

    async def input(self, title: str, placeholder: str | None, timeout_ms: int | None) -> str | None:
        return await self._with_timeout(
            self._call(self._input, title, placeholder, timeout_ms), timeout_ms, None
        )

    async def editor(self, title: str, prefill: str | None, timeout_ms: int | None) -> str | None:
        return await self._with_timeout(
            self._call(self._editor, title, prefill, timeout_ms), timeout_ms, None
        )

    async def notify(self, message: str, notify_type: NotifyType) -> None:
        await self._call(self._notify, message, notify_type)

    async def set_status(self, status_key: str, status_text: str | None) -> None:
        await self._call(self._set_status, status_key, status_text)

    async def set_widget(
        self, widget_key: str, widget_lines: list[str] | None, placement: WidgetPlacement
    ) -> None:
        await self._call(self._set_widget, widget_key, widget_lines, placement)

    async def set_title(self, title: str) -> None:
        await self._call(self._set_title, title)

    async def set_editor_text(self, text: str) -> None:
        await self._call(self._set_editor_text, text)


async def dispatch_extension_ui_request(
    handler: ExtensionUIHandler, request: dict[str, Any]
) -> dict[str, Any] | None:
    """Run `request` (a decoded `extension_ui_request` frame) against `handler`.

    Returns the `extension_ui_response` frame to write back to stdin for
    dialog methods, or `None` for fire-and-forget methods (nothing to send).
    """
    method = request.get("method")
    request_id = request.get("id")
    timeout_ms = request.get("timeout")

    try:
        if method == "select":
            value = await handler.select(request.get("title", ""), request.get("options", []), timeout_ms)
            if value is None:
                return {"type": "extension_ui_response", "id": request_id, "cancelled": True}
            return {"type": "extension_ui_response", "id": request_id, "value": value}

        if method == "confirm":
            confirmed = await handler.confirm(request.get("title", ""), request.get("message"), timeout_ms)
            return {"type": "extension_ui_response", "id": request_id, "confirmed": confirmed}

        if method == "input":
            value = await handler.input(request.get("title", ""), request.get("placeholder"), timeout_ms)
            if value is None:
                return {"type": "extension_ui_response", "id": request_id, "cancelled": True}
            return {"type": "extension_ui_response", "id": request_id, "value": value}

        if method == "editor":
            value = await handler.editor(request.get("title", ""), request.get("prefill"), timeout_ms)
            if value is None:
                return {"type": "extension_ui_response", "id": request_id, "cancelled": True}
            return {"type": "extension_ui_response", "id": request_id, "value": value}

        if method == "notify":
            await handler.notify(request.get("message", ""), request.get("notifyType", "info"))
            return None

        if method == "setStatus":
            await handler.set_status(request.get("statusKey", ""), request.get("statusText"))
            return None

        if method == "setWidget":
            await handler.set_widget(
                request.get("widgetKey", ""),
                request.get("widgetLines"),
                request.get("widgetPlacement", "aboveEditor"),
            )
            return None

        if method == "setTitle":
            await handler.set_title(request.get("title", ""))
            return None

        if method == "set_editor_text":
            await handler.set_editor_text(request.get("text", ""))
            return None

    except Exception:
        # A misbehaving handler must not take down the reader loop or hang
        # a dialog forever -- fall through to the cancellation response
        # below for dialog methods; fire-and-forget methods just drop it.
        if method in ("select", "confirm", "input", "editor"):
            if method == "confirm":
                return {"type": "extension_ui_response", "id": request_id, "confirmed": False}
            return {"type": "extension_ui_response", "id": request_id, "cancelled": True}
        return None

    # Unknown method: no-op rather than raising, for forward compatibility.
    return None
