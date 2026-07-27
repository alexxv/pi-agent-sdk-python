"""MCP support: external servers + custom Python tools, mirroring
claude_agent_sdk's mcp_servers / @tool() / create_sdk_mcp_server() UX.

IMPORTANT: this bridges through the community `pi-mcp-extension` (see the
package README's MCP section) -- verify the exact tool-naming convention it
registers under against a live process before relying on `tools=`/
`exclude_tools=` allowlists that reference MCP tool names.

Custom tools defined with @tool() MUST be at module level (not nested in a
function) -- see pi_agent_sdk.mcp.SdkMcpTool's docstring for why.
"""

import asyncio

from pi_agent_sdk import PiSession, PiSessionOptions, StdioMcpServerConfig, create_pi_mcp_server, tool


@tool("get_status", "Get a fake system status string", {})
async def get_status(args: dict) -> dict:
    return {"content": [{"type": "text", "text": "all systems nominal"}]}


async def main() -> None:
    my_tools_server = create_pi_mcp_server("mytools", [get_status])

    options = PiSessionOptions(
        tools=["read", "bash"],
        mcp_servers={
            # An external MCP server (same shape as claude_agent_sdk.mcp_servers)
            "chrome-devtools": StdioMcpServerConfig(command="npx", args=["-y", "chrome-devtools-mcp@latest"]),
            # A custom Python-defined tool server, via the same bridge
            "mytools": my_tools_server,
        },
    )

    async with PiSession(options) as session:
        await session.prompt("Use the get_status tool and tell me what it says.")
        async for _event in session.receive_response():
            pass


if __name__ == "__main__":
    asyncio.run(main())
