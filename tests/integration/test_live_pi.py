"""Integration tests against a real `pi --mode rpc` process.

Skipped unless a `pi` binary is discoverable (`PI_AGENT_SDK_TEST_BIN` env var,
or `pi` on PATH) -- these were NOT run in the environment this SDK was
originally built in (no npm registry access to install `pi`), so treat them
as unverified until they've actually been run once against a real install.

Run with: `pytest tests/integration -m integration`
(requires `pip install -e .[dev]` and a working `pi` install first).
"""

from __future__ import annotations

import os
import shutil

import pytest

from pi_agent_sdk import PiSession, PiSessionOptions, query
from pi_agent_sdk.types import AgentSettledEvent

pytestmark = pytest.mark.integration


def _pi_binary() -> str | None:
    return os.environ.get("PI_AGENT_SDK_TEST_BIN") or shutil.which("pi")


@pytest.fixture()
def pi_binary() -> str:
    binary = _pi_binary()
    if binary is None:
        pytest.skip("no `pi` binary discoverable (set PI_AGENT_SDK_TEST_BIN or install pi on PATH)")
    return binary


@pytest.mark.asyncio
async def test_query_one_shot(pi_binary: str) -> None:
    options = PiSessionOptions(executable=pi_binary, no_session=True)
    events = [event async for event in query("Reply with exactly: pong", options=options)]
    assert any(isinstance(e, AgentSettledEvent) for e in events)


@pytest.mark.asyncio
async def test_persistent_session_prompt_and_abort(pi_binary: str) -> None:
    options = PiSessionOptions(executable=pi_binary, no_session=True)
    async with PiSession(options) as session:
        await session.prompt("count to 100 slowly, one number per line")
        # exercise abort mid-stream rather than waiting for completion
        await session.abort()


@pytest.mark.asyncio
async def test_session_state_roundtrip(pi_binary: str) -> None:
    options = PiSessionOptions(executable=pi_binary, no_session=True)
    async with PiSession(options) as session:
        state = await session.get_state()
        assert "sessionId" in state or "model" in state
