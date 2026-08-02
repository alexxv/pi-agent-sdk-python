import unittest

from pi_agent_sdk.client.extension_ui import (
    CallbackExtensionUIHandler,
    NullExtensionUIHandler,
    dispatch_extension_ui_request,
)


class TestNullExtensionUIHandler(unittest.IsolatedAsyncioTestCase):
    async def test_select_dialog_cancels(self) -> None:
        handler = NullExtensionUIHandler()
        response = await dispatch_extension_ui_request(
            handler, {"type": "extension_ui_request", "id": "u1", "method": "select", "options": ["a", "b"]}
        )
        self.assertEqual(response, {"type": "extension_ui_response", "id": "u1", "cancelled": True})

    async def test_confirm_dialog_returns_false(self) -> None:
        handler = NullExtensionUIHandler()
        response = await dispatch_extension_ui_request(
            handler, {"type": "extension_ui_request", "id": "u2", "method": "confirm"}
        )
        self.assertEqual(response, {"type": "extension_ui_response", "id": "u2", "confirmed": False})

    async def test_fire_and_forget_returns_none(self) -> None:
        handler = NullExtensionUIHandler()
        response = await dispatch_extension_ui_request(
            handler, {"type": "extension_ui_request", "id": "u3", "method": "notify", "message": "hi"}
        )
        self.assertIsNone(response)


class TestCallbackExtensionUIHandler(unittest.IsolatedAsyncioTestCase):
    async def test_select_uses_callback_value(self) -> None:
        handler = CallbackExtensionUIHandler(select=lambda title, options, timeout_ms: options[0])
        response = await dispatch_extension_ui_request(
            handler,
            {
                "type": "extension_ui_request",
                "id": "u1",
                "method": "select",
                "title": "Pick",
                "options": ["A", "B"],
            },
        )
        self.assertEqual(response, {"type": "extension_ui_response", "id": "u1", "value": "A"})

    async def test_async_callback_supported(self) -> None:
        async def confirmer(title, message, timeout_ms):
            return True

        handler = CallbackExtensionUIHandler(confirm=confirmer)
        response = await dispatch_extension_ui_request(
            handler, {"type": "extension_ui_request", "id": "u2", "method": "confirm"}
        )
        self.assertEqual(response, {"type": "extension_ui_response", "id": "u2", "confirmed": True})

    async def test_notify_calls_callback(self) -> None:
        seen = []
        handler = CallbackExtensionUIHandler(
            notify=lambda message, notify_type: seen.append((message, notify_type))
        )
        response = await dispatch_extension_ui_request(
            handler,
            {
                "type": "extension_ui_request",
                "id": "u3",
                "method": "notify",
                "message": "blocked",
                "notifyType": "warning",
            },
        )
        self.assertIsNone(response)
        self.assertEqual(seen, [("blocked", "warning")])

    async def test_handler_exception_falls_back_to_cancel(self) -> None:
        def boom(title, options, timeout_ms):
            raise RuntimeError("nope")

        handler = CallbackExtensionUIHandler(select=boom)
        response = await dispatch_extension_ui_request(
            handler, {"type": "extension_ui_request", "id": "u4", "method": "select", "options": []}
        )
        self.assertEqual(response, {"type": "extension_ui_response", "id": "u4", "cancelled": True})


if __name__ == "__main__":
    unittest.main()
