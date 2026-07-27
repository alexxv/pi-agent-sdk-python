"""Ephemeral `<cwd>/.pi/mcp.json` plumbing that lets `PiSessionOptions.mcp_servers`
feed the `pi-mcp-extension` bridge (see `pi_agent_sdk.mcp` for background).

Pi's `-e <source>` extension loading bypasses project trust entirely and
installs to a temp directory for that run (`docs/usage.md`/`docs/packages.md`),
so the extension itself always loads. But the extension reads its server
list from a `mcp.json` config file rather than accepting inline CLI
arguments, and that file is a project-local resource gated by project trust
in non-interactive modes -- so `PiSessionOptions.build_rpc_args()` also
passes `--approve` for any spawn where `mcp_servers` is set (see options.py).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pi_agent_sdk.mcp import McpServerConfig, StdioMcpServerConfig, UrlMcpServerConfig


def serialize_mcp_server(config: McpServerConfig) -> dict[str, Any]:
    if isinstance(config, StdioMcpServerConfig):
        out: dict[str, Any] = {"command": config.command, "args": list(config.args)}
        if config.env:
            out["env"] = dict(config.env)
        return out
    if isinstance(config, UrlMcpServerConfig):
        return {"url": config.url}
    raise TypeError(f"unknown MCP server config type: {type(config)!r}")


def build_mcp_json(servers: dict[str, McpServerConfig]) -> dict[str, Any]:
    return {"mcpServers": {name: serialize_mcp_server(cfg) for name, cfg in servers.items()}}


class EphemeralMcpConfig:
    """Writes `<cwd>/.pi/mcp.json` for the lifetime of a session and restores
    whatever was there before (or removes what it created) afterward.

    This is a real, narrow filesystem side effect on the session's `cwd` --
    documented prominently in the package README. Use a dedicated/scratch
    `cwd` if you want zero writes to a real project directory.

    Never overwrites a pre-existing `.pi/mcp.json` without first backing it
    up and restoring it exactly on `restore()`/context-manager exit.
    """

    def __init__(self, cwd: str | Path, servers: dict[str, McpServerConfig]) -> None:
        self._pi_dir = Path(cwd) / ".pi"
        self._mcp_json_path = self._pi_dir / "mcp.json"
        self._servers = servers
        self._backup: bytes | None = None
        self._created_pi_dir = False
        self._active = False

    @property
    def path(self) -> Path:
        return self._mcp_json_path

    def __enter__(self) -> "EphemeralMcpConfig":
        self.write()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.restore()

    def write(self) -> None:
        if self._active:
            return
        self._created_pi_dir = not self._pi_dir.exists()
        self._pi_dir.mkdir(parents=True, exist_ok=True)

        self._backup = self._mcp_json_path.read_bytes() if self._mcp_json_path.exists() else None

        payload = build_mcp_json(self._servers)
        self._mcp_json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        self._active = True

    def restore(self) -> None:
        if not self._active:
            return
        try:
            if self._backup is not None:
                self._mcp_json_path.write_bytes(self._backup)
            else:
                self._mcp_json_path.unlink(missing_ok=True)
            if self._created_pi_dir:
                try:
                    self._pi_dir.rmdir()  # only succeeds if it's now empty
                except OSError:
                    pass
        finally:
            self._active = False
            self._backup = None
