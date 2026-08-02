"""`PiSessionOptions`: configuration for spawning and driving a `pi --mode rpc` process.

Field names deliberately mirror `claude_agent_sdk.ClaudeAgentOptions` where
Pi has an equivalent capability (`mcp_servers`, `tools`, `cwd`, `env`,
`model`), so a developer who knows one SDK can largely guess the other's
options. See the package README for the two capabilities that do *not* have
a Pi equivalent (per-tool permission callback, non-MCP custom tools).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from pi_agent_sdk.mcp import McpServerConfig

if TYPE_CHECKING:
    from pi_agent_sdk.client.extension_ui import ExtensionUIHandler


@dataclass
class PiSessionOptions:
    # --- model / provider ---
    provider: str | None = None
    # Combined "provider/model-id:thinking-level" string, same shape Pi's own
    # CLI --model flag and `resolveCliModel()` accept -- passed straight
    # through, no re-parsing needed.
    model: str | None = None

    # --- session identity / persistence ---
    name: str | None = None
    cwd: str | Path | None = None
    session_dir: str | Path | None = None
    no_session: bool = False

    # --- tool allowlisting (the only real permission-gap mitigation -- see
    # README; this is enforced by pi refusing to register the tool at all,
    # not a callback that could be bypassed) ---
    tools: list[str] | None = None
    exclude_tools: list[str] | None = None
    no_builtin_tools: bool = False
    no_tools: bool = False

    # --- process spawning ---
    executable: str = "pi"
    args_prefix: list[str] = field(default_factory=list)
    extra_cli_args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    stderr: Callable[[str], None] | None = None

    # --- extensions ---
    extensions: list[str] = field(default_factory=list)
    # None = auto (approve only if mcp_servers is set, since that's the only
    # built-in reason this SDK ever needs to write a project-local file);
    # True/False explicitly overrides for one spawn.
    approve_project_trust: bool | None = None

    # --- extension UI dialogs (select/confirm/input/editor) ---
    extension_ui_handler: ExtensionUIHandler | None = None

    # --- MCP (see pi_agent_sdk.mcp and pi_agent_sdk.client.mcp_bridge) ---
    mcp_servers: dict[str, McpServerConfig] | None = None
    mcp_bridge_extension: str = "npm:pi-mcp-extension"

    def build_rpc_args(self) -> list[str]:
        args: list[str] = ["--mode", "rpc"]
        if self.provider:
            args += ["--provider", self.provider]
        if self.model:
            args += ["--model", self.model]
        if self.name:
            args += ["--name", self.name]
        if self.no_session:
            args += ["--no-session"]
        if self.session_dir:
            args += ["--session-dir", str(self.session_dir)]
        if self.tools:
            args += ["--tools", ",".join(self.tools)]
        if self.exclude_tools:
            args += ["--exclude-tools", ",".join(self.exclude_tools)]
        if self.no_builtin_tools:
            args += ["--no-builtin-tools"]
        if self.no_tools:
            args += ["--no-tools"]

        for source in self.extensions:
            args += ["-e", source]
        if self.mcp_servers:
            args += ["-e", self.mcp_bridge_extension]

        approve = self.approve_project_trust
        if approve is None:
            approve = bool(self.mcp_servers)
        if approve:
            args += ["--approve"]
        elif self.approve_project_trust is False:
            args += ["--no-approve"]

        args += self.extra_cli_args
        return args
