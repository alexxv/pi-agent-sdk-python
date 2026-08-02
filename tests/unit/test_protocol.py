import asyncio
import unittest
from collections.abc import AsyncIterator
from typing import Any

from pi_agent_sdk.client.extension_ui import CallbackExtensionUIHandler
from pi_agent_sdk.client.protocol import ProtocolRouter
from pi_agent_sdk.errors import PiConnectionError
from pi_agent_sdk.transport import Transport


class FakeTransport(Transport):
    """An in-memory Transport: `to_client` frames are fed in as if from `pi`'s
    stdout; `written` records everything the router sends via `write()`."""

    def __init__(self, to_client: list[dict[str, Any]]) -> None:
        self._to_client = to_client
        self.written: list[dict[str, Any]] = []
        self._closed = False

    async def connect(self) -> None:
        return None

    async def write(self, data: dict[str, Any]) -> None:
        self.written.append(data)

    async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        for frame in self._to_client:
            yield frame

    async def close(self) -> None:
        self._closed = True

    def is_ready(self) -> bool:
        return not self._closed

    async def end_input(self) -> None:
        return None


class TestProtocolRouter(unittest.IsolatedAsyncioTestCase):
    async def test_response_correlated_by_id(self) -> None:
        transport = FakeTransport([{"id": "req-1", "type": "response", "command": "prompt", "success": True}])
        router = ProtocolRouter(transport)
        router.start()
        response = await router.send_command({"id": "req-1", "type": "prompt", "message": "hi"})
        self.assertEqual(response["command"], "prompt")
        self.assertTrue(response["success"])
        await router.close()

    async def test_events_are_separated_from_responses(self) -> None:
        transport = FakeTransport(
            [
                {"type": "agent_start"},
                {"id": "req-1", "type": "response", "command": "prompt", "success": True},
                {"type": "message_end", "message": {"role": "user", "content": "hi", "timestamp": 1}},
                {"type": "agent_settled"},
            ]
        )
        router = ProtocolRouter(transport)
        router.start()
        response = await router.send_command({"id": "req-1", "type": "prompt", "message": "hi"})
        self.assertTrue(response["success"])

        events = []
        async for frame in router.events():
            events.append(frame)
        self.assertEqual([e["type"] for e in events], ["agent_start", "message_end", "agent_settled"])
        await router.close()

    async def test_extension_ui_dialog_round_trip(self) -> None:
        transport = FakeTransport(
            [
                {
                    "type": "extension_ui_request",
                    "id": "uuid-1",
                    "method": "confirm",
                    "title": "Allow?",
                    "message": "proceed?",
                },
                {"type": "agent_settled"},
            ]
        )
        handler = CallbackExtensionUIHandler(confirm=lambda title, message, timeout_ms: True)
        router = ProtocolRouter(transport, handler)
        router.start()
        events = [frame async for frame in router.events()]
        self.assertEqual(events, [{"type": "agent_settled"}])
        self.assertEqual(
            transport.written,
            [{"type": "extension_ui_response", "id": "uuid-1", "confirmed": True}],
        )
        await router.close()

    async def test_stream_end_fails_pending_commands(self) -> None:
        transport = FakeTransport([])  # stream ends immediately, no response ever arrives
        router = ProtocolRouter(transport)
        router.start()
        with self.assertRaises(PiConnectionError):
            await router.send_command({"id": "req-1", "type": "prompt", "message": "hi"}, timeout=2)
        await router.close()

    async def test_send_command_auto_generates_id(self) -> None:
        # The fake transport doesn't know the id in advance, so we capture it
        # by inspecting what was written and echo a matching response back.
        class EchoTransport(Transport):
            def __init__(self) -> None:
                self.written: list[dict[str, Any]] = []
                self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

            async def connect(self) -> None:
                return None

            async def write(self, data: dict[str, Any]) -> None:
                self.written.append(data)
                await self._queue.put(
                    {"id": data["id"], "type": "response", "command": data["type"], "success": True}
                )

            async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
                while True:
                    yield await self._queue.get()

            async def close(self) -> None:
                return None

            def is_ready(self) -> bool:
                return True

            async def end_input(self) -> None:
                return None

        transport = EchoTransport()
        router = ProtocolRouter(transport)
        router.start()
        response = await router.send_command({"type": "abort"})
        self.assertTrue(response["success"])
        self.assertIn("id", transport.written[0])
        await router.close()


if __name__ == "__main__":
    unittest.main()
