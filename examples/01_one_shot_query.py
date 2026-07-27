"""One-shot query, mirroring claude_agent_sdk's `query()` example.

Requires a `pi` binary on PATH (npm install -g @earendil-works/pi-coding-agent).
"""

import asyncio

from pi_agent_sdk import AssistantMessage, MessageEndEvent, PiSessionOptions, TextContent, query


async def main() -> None:
    options = PiSessionOptions(tools=["read", "bash", "grep"])
    async for event in query("What files are in this directory?", options=options):
        if isinstance(event, MessageEndEvent) and isinstance(event.message, AssistantMessage):
            for block in event.message.content:
                if isinstance(block, TextContent):
                    print(block.text)


if __name__ == "__main__":
    asyncio.run(main())
