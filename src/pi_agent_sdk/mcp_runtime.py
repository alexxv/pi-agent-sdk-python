"""Runnable stdio MCP server: `python -m pi_agent_sdk.mcp_runtime <manifest.json>`.

Spawned by Pi's MCP bridge extension (per the `StdioMcpServerConfig` that
`create_pi_mcp_server()` builds) as its own subprocess, re-importing the
`@tool()`-decorated functions listed in the manifest by module path rather
than sharing them in-process (see `pi_agent_sdk.mcp` for why).

Implements the minimal subset of the MCP stdio JSON-RPC 2.0 protocol needed
for tool discovery and invocation: `initialize`, `notifications/initialized`,
`tools/list`, `tools/call`. No resources/prompts/sampling support -- this
SDK only needs tool calling. Deliberately dependency-free (no `mcp` package
required) so the core SDK keeps its zero-required-dependency footprint;
using the official `mcp` Python package instead is a reasonable future
swap if richer protocol coverage is ever needed.

NOTE: this module has not been exercised against a real Pi
process/`pi-mcp-extension` in this environment (no network access to
install either) -- the JSON-RPC framing and message shapes follow the
publicly documented MCP stdio transport convention, but treat this as
unverified until run end-to-end.
"""

from __future__ import annotations

import asyncio
import functools
import importlib
import inspect
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

_PROTOCOL_VERSION = "2024-11-05"

ToolHandler = Callable[[dict[str, Any]], dict[str, Any] | Awaitable[dict[str, Any]]]


def _load_manifest(manifest_path: str) -> dict[str, Any]:
    data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    return cast(dict[str, Any], data)


def _resolve_tool(module_name: str, qualname: str) -> ToolHandler:
    module = importlib.import_module(module_name)
    obj: Any = functools.reduce(getattr, qualname.split("."), module)
    # `@tool()` returns an `SdkMcpTool`, not the bare function -- unwrap it.
    return cast(ToolHandler, obj.func if hasattr(obj, "func") else obj)


class ToolRegistry:
    def __init__(self, manifest: dict[str, Any]) -> None:
        self.server_name = manifest.get("name", "pi-agent-sdk-tools")
        self._entries: dict[str, dict[str, Any]] = {}
        for spec in manifest.get("tools", []):
            func = _resolve_tool(spec["module"], spec["qualname"])
            self._entries[spec["name"]] = {
                "func": func,
                "description": spec.get("description", ""),
                "input_schema": spec.get("input_schema", {"type": "object", "properties": {}}),
            }

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": entry["description"], "inputSchema": entry["input_schema"]}
            for name, entry in self._entries.items()
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        entry = self._entries.get(name)
        if entry is None:
            return {"content": [{"type": "text", "text": f"unknown tool: {name}"}], "isError": True}
        func = entry["func"]
        try:
            if inspect.iscoroutinefunction(func):
                result = await func(arguments)
            else:
                result = func(arguments)
                if inspect.isawaitable(result):
                    result = await result
        except Exception as exc:
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}

        if isinstance(result, dict) and "content" in result:
            return result
        return {"content": [{"type": "text", "text": json.dumps(result)}], "isError": False}


def _write(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def _handle_request(registry: ToolRegistry, request: dict[str, Any], loop: asyncio.AbstractEventLoop) -> None:
    method = request.get("method")
    request_id = request.get("id")
    is_notification = request_id is None

    if method == "initialize":
        _write(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": _PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": registry.server_name, "version": "0.1.0"},
                },
            }
        )
        return

    if method == "notifications/initialized":
        return  # notification, no response

    if method == "tools/list":
        _write({"jsonrpc": "2.0", "id": request_id, "result": {"tools": registry.list_tools()}})
        return

    if method == "tools/call":
        params = request.get("params", {})
        name = params.get("name", "")
        arguments = params.get("arguments", {})
        result = loop.run_until_complete(registry.call_tool(name, arguments))
        _write({"jsonrpc": "2.0", "id": request_id, "result": result})
        return

    if not is_notification:
        _write(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"method not found: {method}"},
            }
        )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m pi_agent_sdk.mcp_runtime <manifest.json>", file=sys.stderr)
        return 2

    registry = ToolRegistry(_load_manifest(argv[1]))
    loop = asyncio.new_event_loop()
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError:
                continue
            _handle_request(registry, request, loop)
    finally:
        loop.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
