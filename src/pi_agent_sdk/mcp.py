"""MCP server configuration shapes.

Pi has no built-in MCP client (`docs/usage.md`: "It intentionally does not
include built-in MCP..."). Support here works by bridging through a
community extension (`pi-mcp-extension`, listed at pi.dev/packages) that
registers MCP tools into Pi's own `pi.registerTool()` mechanism -- see
`pi_agent_sdk.client.mcp_bridge` for the spawn-time plumbing.

Config shapes intentionally mirror `claude_agent_sdk`'s `mcp_servers` option
(stdio: command/args/env; remote: url) so callers who know one SDK can guess
the other's shape.
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, Union


@dataclass(frozen=True)
class StdioMcpServerConfig:
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None


@dataclass(frozen=True)
class UrlMcpServerConfig:
    url: str


McpServerConfig = Union[StdioMcpServerConfig, UrlMcpServerConfig]

_SIMPLE_TYPE_MAP: dict[type, str] = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _simple_schema_to_json_schema(schema: dict[str, type]) -> dict[str, Any]:
    """Convert Claude SDK's convenience `{"text": str, "count": int}` shape to JSON Schema."""
    properties = {name: {"type": _SIMPLE_TYPE_MAP.get(pytype, "string")} for name, pytype in schema.items()}
    return {"type": "object", "properties": properties, "required": list(schema.keys())}


def _normalize_input_schema(input_schema: dict[str, type] | dict[str, Any]) -> dict[str, Any]:
    if input_schema and all(isinstance(v, type) for v in input_schema.values()):
        simple = {name: typ for name, typ in input_schema.items() if isinstance(typ, type)}
        return _simple_schema_to_json_schema(simple)
    return input_schema  # already JSON Schema


class ToolFunc(Protocol):
    """Module-level tool callable, with the dunders needed for re-import."""

    __module__: str
    __qualname__: str

    def __call__(self, args: dict[str, Any]) -> dict[str, Any] | Awaitable[dict[str, Any]]: ...


@dataclass(frozen=True)
class SdkMcpTool:
    """A Python function registered as an MCP tool via `@tool()`.

    The function must be defined at module level (not a closure/lambda/nested
    def) -- `create_pi_mcp_server()` runs tools in a *separate* subprocess
    (Pi's MCP bridge extension spawns the server itself and can only pass
    `command`/`args`, not a live Python object), so the function is located
    by `module:qualname` and re-imported there rather than pickled/shared.
    """

    name: str
    description: str
    input_schema: dict[str, Any]
    func: ToolFunc

    @property
    def import_path(self) -> tuple[str, str]:
        module = self.func.__module__
        qualname = self.func.__qualname__
        if "<locals>" in qualname or module == "__main__":
            raise ValueError(
                f"@tool()-decorated function {qualname!r} must be defined at module level in an "
                "importable module (not a closure, lambda, or a script run as __main__) -- it needs "
                "to be re-importable by a separate subprocess spawned by Pi's MCP bridge extension."
            )
        return module, qualname


def tool(
    name: str, description: str, input_schema: dict[str, type] | dict[str, Any]
) -> Callable[[ToolFunc], SdkMcpTool]:
    """Decorator defining an MCP tool, mirroring `claude_agent_sdk.tool()`.

    `input_schema` accepts either the convenience shape (`{"text": str}`) or
    a full JSON Schema dict, same as Claude SDK's `@tool()`.
    """

    def decorator(func: ToolFunc) -> SdkMcpTool:
        return SdkMcpTool(
            name=name, description=description, input_schema=_normalize_input_schema(input_schema), func=func
        )

    return decorator


def create_pi_mcp_server(
    name: str, tools: list[SdkMcpTool], *, manifest_dir: str | Path | None = None
) -> StdioMcpServerConfig:
    """Expose Python `@tool()` functions to Pi as a stdio MCP server.

    Writes a small JSON manifest (each tool's module/qualname/name/
    description/input_schema) that `pi_agent_sdk.mcp_runtime` re-imports on
    startup, and returns a `StdioMcpServerConfig` pointing at
    `python -m pi_agent_sdk.mcp_runtime <manifest-path>` -- to be inserted
    into `PiSessionOptions.mcp_servers` alongside any external MCP servers.

    This is necessarily an extra child process: Pi's tool-calling loop runs
    in a different language runtime (Node/Bun) than this Python process, so
    there's no way to wire the two together in-process the way
    `claude_agent_sdk.create_sdk_mcp_server()` can within a single Node
    process.
    """
    manifest = {
        "name": name,
        "tools": [
            {
                "module": t.import_path[0],
                "qualname": t.import_path[1],
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in tools
        ],
    }
    directory = Path(manifest_dir) if manifest_dir else Path(tempfile.gettempdir())
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / f"pi_agent_sdk_mcp_manifest_{name}.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    return StdioMcpServerConfig(
        command=sys.executable, args=["-m", "pi_agent_sdk.mcp_runtime", str(manifest_path)]
    )


def mcp_tool_name(server: str, tool: str, *, separator: str = "__", prefix: str = "mcp") -> str:
    """Build the name an MCP-sourced tool is registered under.

    Defaults to Claude Agent SDK's `mcp__<server>__<tool>` convention.
    The *actual* naming convention used by whichever `pi-mcp-extension`
    build is pinned has NOT been verified against a live process (the
    ecosystem is fragmented across several forks with no documented,
    stable convention) -- treat this default as a starting guess and
    confirm empirically, adjusting `separator`/`prefix` if needed, before
    relying on it in `tools=[...]`/`exclude_tools=[...]` allowlists.
    """
    return f"{prefix}{separator}{server}{separator}{tool}"
