import unittest

from pi_agent_sdk.client.options import PiSessionOptions
from pi_agent_sdk.mcp import StdioMcpServerConfig


class TestBuildRpcArgs(unittest.TestCase):
    def test_defaults(self) -> None:
        args = PiSessionOptions().build_rpc_args()
        self.assertEqual(args, ["--mode", "rpc"])

    def test_provider_model_name(self) -> None:
        args = PiSessionOptions(
            provider="anthropic", model="anthropic/claude-opus-4-5:high", name="my-session"
        ).build_rpc_args()
        self.assertEqual(
            args,
            [
                "--mode",
                "rpc",
                "--provider",
                "anthropic",
                "--model",
                "anthropic/claude-opus-4-5:high",
                "--name",
                "my-session",
            ],
        )

    def test_no_session_and_session_dir(self) -> None:
        args = PiSessionOptions(no_session=True, session_dir="/tmp/sessions").build_rpc_args()
        self.assertIn("--no-session", args)
        self.assertIn("--session-dir", args)
        self.assertIn("/tmp/sessions", args)

    def test_tool_allowlist_flags(self) -> None:
        args = PiSessionOptions(tools=["read", "grep"], exclude_tools=["bash"]).build_rpc_args()
        self.assertIn("--tools", args)
        self.assertIn("read,grep", args)
        self.assertIn("--exclude-tools", args)
        self.assertIn("bash", args)

    def test_no_builtin_and_no_tools_flags(self) -> None:
        args = PiSessionOptions(no_builtin_tools=True, no_tools=True).build_rpc_args()
        self.assertIn("--no-builtin-tools", args)
        self.assertIn("--no-tools", args)

    def test_mcp_servers_triggers_bridge_extension_and_approve(self) -> None:
        args = PiSessionOptions(
            mcp_servers={"calc": StdioMcpServerConfig(command="npx", args=["-y", "calc-mcp"])}
        ).build_rpc_args()
        self.assertIn("-e", args)
        self.assertIn("npm:pi-mcp-extension", args)
        self.assertIn("--approve", args)

    def test_custom_bridge_extension_pin(self) -> None:
        args = PiSessionOptions(
            mcp_servers={"calc": StdioMcpServerConfig(command="npx", args=[])},
            mcp_bridge_extension="git:github.com/scaryrawr/pi-mcp@v1",
        ).build_rpc_args()
        self.assertIn("git:github.com/scaryrawr/pi-mcp@v1", args)

    def test_explicit_no_approve_overrides_default(self) -> None:
        args = PiSessionOptions(
            mcp_servers={"calc": StdioMcpServerConfig(command="npx", args=[])},
            approve_project_trust=False,
        ).build_rpc_args()
        self.assertIn("--no-approve", args)
        self.assertNotIn("--approve", args)

    def test_extensions_repeatable(self) -> None:
        args = PiSessionOptions(extensions=["./a.ts", "npm:@foo/bar"]).build_rpc_args()
        self.assertEqual(args.count("-e"), 2)
        self.assertIn("./a.ts", args)
        self.assertIn("npm:@foo/bar", args)

    def test_extra_cli_args_appended_last(self) -> None:
        args = PiSessionOptions(extra_cli_args=["--debug"]).build_rpc_args()
        self.assertEqual(args[-1], "--debug")


if __name__ == "__main__":
    unittest.main()
