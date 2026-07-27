"""Exercises `SubprocessCliTransport` against a real OS subprocess (a small
fake stand-in for `pi --mode rpc`, since the real binary isn't available in
this environment). This is the one test in the offline suite that touches
real process spawning/stdio pipes rather than an in-memory fake Transport.
"""

import sys
import unittest
from pathlib import Path

from pi_agent_sdk.client.protocol import ProtocolRouter
from pi_agent_sdk.transport.subprocess_cli import SubprocessCliTransport
from pi_agent_sdk.types import AgentSettledEvent, AssistantMessage, MessageEndEvent, parse_event

FAKE_CLI = Path(__file__).parent.parent / "fixtures" / "fake_pi_cli.py"


class TestSubprocessCliTransport(unittest.IsolatedAsyncioTestCase):
    async def test_real_process_prompt_round_trip(self) -> None:
        transport = SubprocessCliTransport(
            executable=sys.executable, args_prefix=[str(FAKE_CLI)], rpc_args=[]
        )
        router = ProtocolRouter(transport)
        await transport.connect()
        router.start()

        response = await router.send_command({"id": "req-1", "type": "prompt", "message": "hello"})
        self.assertTrue(response["success"])

        events = []
        async for frame in router.events():
            events.append(parse_event(frame))
            if isinstance(events[-1], AgentSettledEvent):
                break

        message_end = next(e for e in events if isinstance(e, MessageEndEvent))
        self.assertIsInstance(message_end.message, AssistantMessage)
        self.assertEqual(message_end.message.content[0].text, "echo: hello")

        await router.close()
        await transport.close()

    async def test_unsupported_command_reports_failure(self) -> None:
        transport = SubprocessCliTransport(
            executable=sys.executable, args_prefix=[str(FAKE_CLI)], rpc_args=[]
        )
        router = ProtocolRouter(transport)
        await transport.connect()
        router.start()

        response = await router.send_command({"id": "req-1", "type": "get_state"})
        self.assertFalse(response["success"])
        self.assertEqual(response["error"], "unsupported in fake CLI")

        await router.close()
        await transport.close()

    async def test_missing_executable_raises_connection_error(self) -> None:
        from pi_agent_sdk.errors import PiConnectionError

        transport = SubprocessCliTransport(
            executable="this-binary-does-not-exist-anywhere", args_prefix=[], rpc_args=[]
        )
        with self.assertRaises(PiConnectionError):
            await transport.connect()


if __name__ == "__main__":
    unittest.main()
