"""Persistent session with streaming text output, mirroring
claude_agent_sdk.ClaudeSDKClient's usage pattern.
"""

import asyncio

from pi_agent_sdk import PiSession, PiSessionOptions
from pi_agent_sdk.types import MessageUpdateEvent, TextDeltaEvt


async def main() -> None:
    options = PiSessionOptions(tools=["read", "grep", "find", "ls"])
    async with PiSession(options) as session:
        await session.prompt("Summarize what this project does in two sentences.")
        async for event in session.receive_response():
            if isinstance(event, MessageUpdateEvent) and isinstance(
                event.assistantMessageEvent, TextDeltaEvt
            ):
                print(event.assistantMessageEvent.delta, end="", flush=True)
        print()

        # Same session, second turn -- full conversation context is retained.
        await session.prompt("Now list the three biggest risks in the codebase.")
        async for event in session.receive_response():
            if isinstance(event, MessageUpdateEvent) and isinstance(
                event.assistantMessageEvent, TextDeltaEvt
            ):
                print(event.assistantMessageEvent.delta, end="", flush=True)
        print()


if __name__ == "__main__":
    asyncio.run(main())
