"""`query()`: one-shot async generator, mirrors `claude_agent_sdk.query()`."""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator

from pi_agent_sdk.client.options import PiSessionOptions
from pi_agent_sdk.client.session import PiSession
from pi_agent_sdk.transport import Transport
from pi_agent_sdk.types import AgentSessionEvent


async def query(
    prompt: str, options: PiSessionOptions | None = None, transport: Transport | None = None
) -> AsyncIterator[AgentSessionEvent]:
    """Run a single prompt against a fresh `pi --mode rpc` process and stream events.

    Spawns its own process, connects, sends `prompt`, streams events through
    `agent_settled`, then closes -- the Pi-specific analogue of
    `claude_agent_sdk.query()`. For multi-turn conversations or fine-grained
    control, use `PiSession` directly. `transport` is an escape hatch for
    tests/custom transports, mirroring `claude_agent_sdk.query()`'s own
    `transport` parameter.
    """
    opts = options or PiSessionOptions()
    if not opts.no_session and opts.session_dir is None:
        # A one-shot call shouldn't silently persist a session file unless
        # the caller explicitly opted in -- match "query" semantics, not
        # "start a long-lived session".
        opts = dataclasses.replace(opts, no_session=True)

    async with PiSession(opts, transport=transport) as session:
        await session.prompt(prompt)
        async for event in session.receive_response():
            yield event
