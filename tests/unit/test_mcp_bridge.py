import json
import tempfile
import unittest
from pathlib import Path

from pi_agent_sdk.client.mcp_bridge import EphemeralMcpConfig, build_mcp_json
from pi_agent_sdk.mcp import StdioMcpServerConfig, UrlMcpServerConfig


class TestBuildMcpJson(unittest.TestCase):
    def test_stdio_and_url_servers(self) -> None:
        payload = build_mcp_json(
            {
                "calc": StdioMcpServerConfig(command="npx", args=["-y", "calc-mcp"], env={"FOO": "bar"}),
                "remote": UrlMcpServerConfig(url="https://example.com/mcp"),
            }
        )
        self.assertEqual(
            payload,
            {
                "mcpServers": {
                    "calc": {"command": "npx", "args": ["-y", "calc-mcp"], "env": {"FOO": "bar"}},
                    "remote": {"url": "https://example.com/mcp"},
                }
            },
        )


class TestEphemeralMcpConfig(unittest.TestCase):
    def test_writes_and_restores_when_nothing_existed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            servers = {"calc": StdioMcpServerConfig(command="npx", args=["calc-mcp"])}
            cfg = EphemeralMcpConfig(cwd, servers)
            cfg.write()

            self.assertTrue(cfg.path.exists())
            written = json.loads(cfg.path.read_text())
            self.assertEqual(written["mcpServers"]["calc"]["command"], "npx")

            cfg.restore()
            self.assertFalse(cfg.path.exists())
            self.assertFalse((cwd / ".pi").exists())  # created dir cleaned up too

    def test_backs_up_and_restores_pre_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            pi_dir = cwd / ".pi"
            pi_dir.mkdir()
            original = '{"mcpServers": {"existing": {"command": "something"}}}'
            (pi_dir / "mcp.json").write_text(original)

            cfg = EphemeralMcpConfig(cwd, {"calc": StdioMcpServerConfig(command="npx", args=[])})
            cfg.write()
            self.assertNotEqual(cfg.path.read_text(), original)

            cfg.restore()
            self.assertEqual(cfg.path.read_text(), original)
            self.assertTrue(pi_dir.exists())  # pre-existing dir is never removed

    def test_context_manager_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            with EphemeralMcpConfig(cwd, {"calc": StdioMcpServerConfig(command="npx", args=[])}) as cfg:
                self.assertTrue(cfg.path.exists())
            self.assertFalse(cfg.path.exists())


if __name__ == "__main__":
    unittest.main()
