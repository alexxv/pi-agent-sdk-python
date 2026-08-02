"""Steering (interrupt-and-redirect) and follow-up (queue-for-later) messages
while the agent is streaming, per docs/rpc.md's `streamingBehavior` option.
"""

import asyncio

from pi_agent_sdk import PiSession, PiSessionOptions


async def main() -> None:
    async with PiSession(PiSessionOptions(tools=["read", "bash"])) as session:
        await session.prompt("Write a long story about a robot")

        # Give the agent a moment to start streaming, then redirect it.
        await asyncio.sleep(2)
        await session.steer("Actually, stop the story and just say 'ok' instead")

        async for _event in session.receive_response():
            pass  # drain to completion; see example 02 for printing deltas

        # Queue something for after the agent settles entirely.
        await session.follow_up("Now just print today's date via bash")
        async for _event in session.receive_response():
            pass


if __name__ == "__main__":
    asyncio.run(main())
