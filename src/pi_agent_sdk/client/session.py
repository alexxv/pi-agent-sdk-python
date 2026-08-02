"""`PiSession`: persistent async client for one `pi --mode rpc` process.

Mirrors `claude_agent_sdk.ClaudeSDKClient`'s shape (async context manager,
`connect()`/`receive_messages()`-equivalent/`interrupt()`-equivalent/
`disconnect()`) adapted to Pi's actual RPC command set -- see
`docs/rpc.md` mapping table in the project plan for the full command list.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

from pi_agent_sdk.client.mcp_bridge import EphemeralMcpConfig
from pi_agent_sdk.client.options import PiSessionOptions
from pi_agent_sdk.client.protocol import ProtocolRouter
from pi_agent_sdk.errors import PiCommandError, PiConnectionError
from pi_agent_sdk.transport import Transport
from pi_agent_sdk.transport.subprocess_cli import SubprocessCliTransport
from pi_agent_sdk.types import (
    AgentMessage,
    AgentSessionEvent,
    AgentSettledEvent,
    CompactionResult,
    Model,
    parse_agent_message,
    parse_compaction_result,
    parse_event,
    parse_model,
)


def _response_data(response: dict[str, Any]) -> dict[str, Any]:
    data = response.get("data", {})
    return cast(dict[str, Any], data) if isinstance(data, dict) else {}


class PiSession:
    def __init__(self, options: PiSessionOptions | None = None, transport: Transport | None = None) -> None:
        self._options = options or PiSessionOptions()
        self._transport_override = transport
        self._transport: Transport | None = None
        self._protocol: ProtocolRouter | None = None
        self._mcp_config: EphemeralMcpConfig | None = None
        self._events_iter: AsyncIterator[dict[str, Any]] | None = None

    async def __aenter__(self) -> PiSession:
        await self.connect()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.disconnect()

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        if self._protocol is not None:
            return

        if self._options.mcp_servers:
            cwd = self._options.cwd or Path.cwd()
            self._mcp_config = EphemeralMcpConfig(cwd, self._options.mcp_servers)
            self._mcp_config.write()

        transport = self._transport_override
        if transport is None:
            transport = SubprocessCliTransport(
                executable=self._options.executable,
                args_prefix=self._options.args_prefix,
                rpc_args=self._options.build_rpc_args(),
                cwd=str(self._options.cwd) if self._options.cwd else None,
                env=self._options.env,
                stderr_callback=self._options.stderr,
            )
        self._transport = transport
        await transport.connect()

        self._protocol = ProtocolRouter(transport, self._options.extension_ui_handler)
        self._protocol.start()
        self._events_iter = self._protocol.events()

    async def disconnect(self) -> None:
        if self._protocol is not None:
            await self._protocol.close()
            self._protocol = None
        if self._transport is not None:
            await self._transport.close()
            self._transport = None
        if self._mcp_config is not None:
            self._mcp_config.restore()
            self._mcp_config = None
        self._events_iter = None

    def _require_protocol(self) -> ProtocolRouter:
        if self._protocol is None:
            raise PiConnectionError("session is not connected; call connect() or use `async with`")
        return self._protocol

    async def _send(self, command: dict[str, Any]) -> dict[str, Any]:
        response = await self._require_protocol().send_command(command)
        if not response.get("success", False):
            raise PiCommandError(
                response.get("command", command.get("type", "?")),
                response.get("error", "unknown error"),
            )
        return response

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    async def subscribe(self) -> AsyncIterator[AgentSessionEvent]:
        """Yield every event frame as a typed `AgentSessionEvent`, in arrival order.

        Only one active consumer is supported at a time -- see
        `ProtocolRouter.events()`.
        """
        protocol = self._require_protocol()
        if self._events_iter is None:
            self._events_iter = protocol.events()
        async for frame in self._events_iter:
            yield parse_event(frame)

    async def receive_response(self) -> AsyncIterator[AgentSessionEvent]:
        """Yield events until (and including) `agent_settled` -- Pi's completion signal.

        The Pi-specific analogue of Claude SDK's `receive_response()`,
        which watches for `ResultMessage` instead.
        """
        async for event in self.subscribe():
            yield event
            if isinstance(event, AgentSettledEvent):
                return

    # ------------------------------------------------------------------
    # Prompting
    # ------------------------------------------------------------------

    async def prompt(
        self,
        message: str,
        *,
        images: list[dict[str, Any]] | None = None,
        streaming_behavior: str | None = None,
    ) -> None:
        command: dict[str, Any] = {"type": "prompt", "message": message}
        if images:
            command["images"] = images
        if streaming_behavior:
            command["streamingBehavior"] = streaming_behavior
        await self._send(command)

    async def steer(self, message: str, *, images: list[dict[str, Any]] | None = None) -> None:
        command: dict[str, Any] = {"type": "steer", "message": message}
        if images:
            command["images"] = images
        await self._send(command)

    async def follow_up(self, message: str, *, images: list[dict[str, Any]] | None = None) -> None:
        command: dict[str, Any] = {"type": "follow_up", "message": message}
        if images:
            command["images"] = images
        await self._send(command)

    async def abort(self) -> None:
        """Abort the current agent operation (Claude SDK calls this `interrupt()`)."""
        await self._send({"type": "abort"})

    # ------------------------------------------------------------------
    # Session lifecycle (new/switch/fork/clone)
    # ------------------------------------------------------------------

    async def new_session(self, parent_session: str | None = None) -> bool:
        """Returns True if an extension's `session_before_switch` handler cancelled it."""
        command: dict[str, Any] = {"type": "new_session"}
        if parent_session:
            command["parentSession"] = parent_session
        response = await self._send(command)
        return bool(_response_data(response).get("cancelled", False))

    async def switch_session(self, session_path: str) -> bool:
        response = await self._send({"type": "switch_session", "sessionPath": session_path})
        return bool(_response_data(response).get("cancelled", False))

    async def fork(self, entry_id: str) -> dict[str, Any]:
        response = await self._send({"type": "fork", "entryId": entry_id})
        return _response_data(response)

    async def clone(self) -> bool:
        response = await self._send({"type": "clone"})
        return bool(_response_data(response).get("cancelled", False))

    async def get_fork_messages(self) -> list[dict[str, Any]]:
        response = await self._send({"type": "get_fork_messages"})
        messages = _response_data(response).get("messages", [])
        return cast(list[dict[str, Any]], messages)

    # ------------------------------------------------------------------
    # State / messages / entries
    # ------------------------------------------------------------------

    async def get_state(self) -> dict[str, Any]:
        response = await self._send({"type": "get_state"})
        return _response_data(response)

    async def get_messages(self) -> list[AgentMessage]:
        response = await self._send({"type": "get_messages"})
        messages = _response_data(response).get("messages", [])
        return [parse_agent_message(m) for m in messages]

    async def get_last_assistant_text(self) -> str | None:
        response = await self._send({"type": "get_last_assistant_text"})
        text = _response_data(response).get("text")
        return cast(str | None, text)

    async def get_entries(self, since: str | None = None) -> dict[str, Any]:
        """Returns `{"entries": [...], "leafId": str|None}`. `since` is a cursor (last-seen entry id)."""
        command: dict[str, Any] = {"type": "get_entries"}
        if since:
            command["since"] = since
        response = await self._send(command)
        return _response_data(response)

    async def get_tree(self) -> dict[str, Any]:
        response = await self._send({"type": "get_tree"})
        return _response_data(response)

    async def get_session_stats(self) -> dict[str, Any]:
        response = await self._send({"type": "get_session_stats"})
        return _response_data(response)

    async def set_session_name(self, name: str) -> None:
        await self._send({"type": "set_session_name", "name": name})

    async def get_commands(self) -> list[dict[str, Any]]:
        response = await self._send({"type": "get_commands"})
        commands = _response_data(response).get("commands", [])
        return cast(list[dict[str, Any]], commands)

    async def export_html(self, output_path: str | None = None) -> str:
        command: dict[str, Any] = {"type": "export_html"}
        if output_path:
            command["outputPath"] = output_path
        response = await self._send(command)
        path = _response_data(response).get("path", "")
        return cast(str, path)

    # ------------------------------------------------------------------
    # Model / thinking level
    # ------------------------------------------------------------------

    async def set_model(self, provider: str, model_id: str) -> Model:
        response = await self._send({"type": "set_model", "provider": provider, "modelId": model_id})
        return parse_model(_response_data(response))

    async def cycle_model(self) -> dict[str, Any] | None:
        response = await self._send({"type": "cycle_model"})
        data = response.get("data")
        return cast(dict[str, Any] | None, data) if data is None or isinstance(data, dict) else None

    async def get_available_models(self) -> list[Model]:
        response = await self._send({"type": "get_available_models"})
        models = _response_data(response).get("models", [])
        return [parse_model(m) for m in models]

    async def set_thinking_level(self, level: str) -> None:
        await self._send({"type": "set_thinking_level", "level": level})

    async def cycle_thinking_level(self) -> str | None:
        response = await self._send({"type": "cycle_thinking_level"})
        data = response.get("data")
        if not isinstance(data, dict):
            return None
        level = data.get("level")
        return cast(str | None, level)

    async def get_available_thinking_levels(self) -> list[str]:
        response = await self._send({"type": "get_available_thinking_levels"})
        levels = _response_data(response).get("levels", [])
        return cast(list[str], levels)

    # ------------------------------------------------------------------
    # Queueing modes
    # ------------------------------------------------------------------

    async def set_steering_mode(self, mode: str) -> None:
        await self._send({"type": "set_steering_mode", "mode": mode})

    async def set_follow_up_mode(self, mode: str) -> None:
        await self._send({"type": "set_follow_up_mode", "mode": mode})

    # ------------------------------------------------------------------
    # Compaction / retry
    # ------------------------------------------------------------------

    async def compact(self, custom_instructions: str | None = None) -> CompactionResult | None:
        command: dict[str, Any] = {"type": "compact"}
        if custom_instructions:
            command["customInstructions"] = custom_instructions
        response = await self._send(command)
        data = response.get("data")
        return parse_compaction_result(
            cast(dict[str, Any] | None, data) if data is None or isinstance(data, dict) else None
        )

    async def set_auto_compaction(self, enabled: bool) -> None:
        await self._send({"type": "set_auto_compaction", "enabled": enabled})

    async def set_auto_retry(self, enabled: bool) -> None:
        await self._send({"type": "set_auto_retry", "enabled": enabled})

    async def abort_retry(self) -> None:
        await self._send({"type": "abort_retry"})

    # ------------------------------------------------------------------
    # Bash (direct RPC command -- distinct from the LLM-invoked bash tool)
    # ------------------------------------------------------------------

    async def bash(self, command_str: str) -> dict[str, Any]:
        """Execute a shell command immediately and return its `BashResult`.

        Per `docs/rpc.md`, the output only enters LLM context on the *next*
        `prompt()` call, not immediately.
        """
        response = await self._send({"type": "bash", "command": command_str})
        return _response_data(response)

    async def abort_bash(self) -> None:
        await self._send({"type": "abort_bash"})
