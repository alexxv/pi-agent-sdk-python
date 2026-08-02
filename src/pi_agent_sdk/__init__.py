"""pi_agent_sdk -- Python SDK for the Pi coding agent (earendil-works/pi).

Wraps Pi's documented RPC mode (`pi --mode rpc`, JSONL over stdio) the same
way `claude_agent_sdk` wraps the Claude Code CLI: spawn the agent binary,
speak its wire protocol, expose a clean async Python API on top.

Two capabilities Claude Agent SDK has that Pi's protocol genuinely does not:
1. No per-tool permission callback (`can_use_tool` has no Pi equivalent) --
   the only real gate is a static tool allowlist at spawn time
   (`PiSessionOptions.tools`/`exclude_tools`/`no_builtin_tools`/`no_tools`).
2. No custom-tool injection without MCP -- `create_pi_mcp_server()`/`@tool()`
   close this gap by routing custom Python tools through the same MCP
   bridge used for external MCP servers, at the cost of an extra child
   process (Pi's tool loop runs in a different language runtime).

See the package README for details on both.
"""

from __future__ import annotations

from pi_agent_sdk._version import __version__
from pi_agent_sdk.client.extension_ui import (
    CallbackExtensionUIHandler,
    ExtensionUIHandler,
    NullExtensionUIHandler,
)
from pi_agent_sdk.client.options import PiSessionOptions
from pi_agent_sdk.client.query import query
from pi_agent_sdk.client.session import PiSession
from pi_agent_sdk.errors import (
    PiCommandError,
    PiConnectionError,
    PiProcessExitedError,
    PiSDKError,
    PiTimeoutError,
)
from pi_agent_sdk.mcp import (
    McpServerConfig,
    SdkMcpTool,
    StdioMcpServerConfig,
    UrlMcpServerConfig,
    create_pi_mcp_server,
    mcp_tool_name,
    tool,
)
from pi_agent_sdk.sessions.reader import (
    ParsedSession,
    SessionSummary,
    get_session_info,
    get_session_messages,
    get_tree as get_session_tree,
    list_all_sessions,
    list_sessions,
    read_session_file,
)
from pi_agent_sdk.transport import Transport
from pi_agent_sdk.types import (
    AgentEndEvent,
    AgentMessage,
    AgentSessionEvent,
    AgentSettledEvent,
    AgentStartEvent,
    AssistantMessage,
    BashExecutionMessage,
    BranchSummaryMessage,
    CompactionSummaryMessage,
    CustomMessage,
    ImageContent,
    MessageEndEvent,
    MessageStartEvent,
    MessageUpdateEvent,
    Model,
    TextContent,
    ThinkingContent,
    ToolCallContent,
    ToolExecutionEndEvent,
    ToolExecutionStartEvent,
    ToolExecutionUpdateEvent,
    ToolResultMessage,
    TurnEndEvent,
    TurnStartEvent,
    Usage,
    UserMessage,
)

__all__ = [
    "__version__",
    # client
    "PiSession",
    "PiSessionOptions",
    "query",
    "Transport",
    # extension UI
    "ExtensionUIHandler",
    "NullExtensionUIHandler",
    "CallbackExtensionUIHandler",
    # mcp
    "McpServerConfig",
    "StdioMcpServerConfig",
    "UrlMcpServerConfig",
    "mcp_tool_name",
    "tool",
    "SdkMcpTool",
    "create_pi_mcp_server",
    # errors
    "PiSDKError",
    "PiConnectionError",
    "PiCommandError",
    "PiProcessExitedError",
    "PiTimeoutError",
    # types
    "AgentMessage",
    "AgentSessionEvent",
    "UserMessage",
    "AssistantMessage",
    "ToolResultMessage",
    "BashExecutionMessage",
    "CustomMessage",
    "BranchSummaryMessage",
    "CompactionSummaryMessage",
    "Model",
    "Usage",
    "TextContent",
    "ImageContent",
    "ThinkingContent",
    "ToolCallContent",
    "AgentStartEvent",
    "AgentEndEvent",
    "AgentSettledEvent",
    "TurnStartEvent",
    "TurnEndEvent",
    "MessageStartEvent",
    "MessageUpdateEvent",
    "MessageEndEvent",
    "ToolExecutionStartEvent",
    "ToolExecutionUpdateEvent",
    "ToolExecutionEndEvent",
    # sessions
    "ParsedSession",
    "SessionSummary",
    "list_sessions",
    "list_all_sessions",
    "get_session_messages",
    "get_session_info",
    "get_session_tree",
    "read_session_file",
]
