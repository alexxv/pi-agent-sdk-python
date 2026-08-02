"""End-to-end (offline) tests for PiSession/query() against a fake transport
that behaves like a real `pi --mode rpc` process for the frames it's told
about -- no live `pi` binary involved.
"""

import asyncio
import unittest
from collections.abc import AsyncIterator
from typing import Any

from pi_agent_sdk.client.options import PiSessionOptions
from pi_agent_sdk.client.query import query
from pi_agent_sdk.client.session import PiSession
from pi_agent_sdk.errors import PiCommandError
from pi_agent_sdk.transport import Transport
from pi_agent_sdk.types import AgentSettledEvent, AssistantMessage, MessageEndEvent


class ScriptedTransport(Transport):
    """Replays a canned response for each command `type`, then a fixed event
    stream, mimicking a real `pi --mode rpc` conversation."""

    def __init__(self, responses_by_command: dict[str, dict[str, Any]], events: list[dict[str, Any]]) -> None:
        self._responses_by_command = responses_by_command
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        for event in events:
            self._queue.put_nowait(event)
        self.written: list[dict[str, Any]] = []
        self._closed = False

    async def connect(self) -> None:
        return None

    async def write(self, data: dict[str, Any]) -> None:
        self.written.append(data)
        template = self._responses_by_command.get(data["type"])
        if template is not None:
            await self._queue.put({**template, "id": data["id"]})

    async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        while not self._closed:
            yield await self._queue.get()

    async def close(self) -> None:
        self._closed = True
        await self._queue.put({"type": "__never_matches__"})

    def is_ready(self) -> bool:
        return not self._closed

    async def end_input(self) -> None:
        return None


def _assistant_message_end_event(text: str) -> dict[str, Any]:
    return {
        "type": "message_end",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": text}],
            "provider": "anthropic",
            "model": "claude-sonnet-4-5",
            "api": "anthropic-messages",
            "usage": {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0, "cost": {}},
            "stopReason": "stop",
            "timestamp": 1,
        },
    }


class TestPiSession(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_then_receive_response_until_settled(self) -> None:
        transport = ScriptedTransport(
            responses_by_command={"prompt": {"type": "response", "command": "prompt", "success": True}},
            events=[
                {"type": "agent_start"},
                _assistant_message_end_event("Hello!"),
                {"type": "agent_settled"},
            ],
        )
        session = PiSession(transport=transport)
        await session.connect()
        await session.prompt("hi")

        events = [event async for event in session.receive_response()]
        self.assertEqual(len(events), 3)
        self.assertIsInstance(events[1], MessageEndEvent)
        self.assertIsInstance(events[1].message, AssistantMessage)
        self.assertEqual(events[1].message.content[0].text, "Hello!")
        self.assertIsInstance(events[-1], AgentSettledEvent)

        await session.disconnect()

    async def test_command_failure_raises_pi_command_error(self) -> None:
        transport = ScriptedTransport(
            responses_by_command={
                "set_model": {
                    "type": "response",
                    "command": "set_model",
                    "success": False,
                    "error": "Model not found: invalid/model",
                }
            },
            events=[],
        )
        session = PiSession(transport=transport)
        await session.connect()
        with self.assertRaises(PiCommandError) as ctx:
            await session.set_model("invalid", "model")
        self.assertIn("Model not found", str(ctx.exception))
        await session.disconnect()

    async def test_context_manager_connects_and_disconnects(self) -> None:
        transport = ScriptedTransport(responses_by_command={}, events=[])
        async with PiSession(transport=transport) as session:
            self.assertIsNotNone(session._protocol)  # connected
        # after __aexit__, using the session again should fail cleanly
        from pi_agent_sdk.errors import PiConnectionError

        with self.assertRaises(PiConnectionError):
            await session.abort()

    async def test_bash_command_shape(self) -> None:
        transport = ScriptedTransport(
            responses_by_command={
                "bash": {
                    "type": "response",
                    "command": "bash",
                    "success": True,
                    "data": {"output": "total 0\n", "exitCode": 0, "cancelled": False, "truncated": False},
                }
            },
            events=[],
        )
        session = PiSession(transport=transport)
        await session.connect()
        result = await session.bash("ls -la")
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(transport.written[0]["type"], "bash")
        self.assertEqual(transport.written[0]["command"], "ls -la")
        await session.disconnect()


class TestQueryFunction(unittest.IsolatedAsyncioTestCase):
    async def test_query_defaults_to_no_session(self) -> None:
        transport = ScriptedTransport(
            responses_by_command={"prompt": {"type": "response", "command": "prompt", "success": True}},
            events=[{"type": "agent_settled"}],
        )
        events = [event async for event in query("hi", transport=transport)]
        self.assertEqual(len(events), 1)
        self.assertIsInstance(events[0], AgentSettledEvent)

    async def test_query_respects_explicit_session_dir(self) -> None:
        # When a caller explicitly sets session_dir, query() must not force
        # no_session=True on top of it.
        opts = PiSessionOptions(session_dir="/tmp/whatever")
        transport = ScriptedTransport(
            responses_by_command={"prompt": {"type": "response", "command": "prompt", "success": True}},
            events=[{"type": "agent_settled"}],
        )
        async for _ in query("hi", options=opts, transport=transport):
            pass
        self.assertFalse(opts.no_session)


if __name__ == "__main__":
    unittest.main()
