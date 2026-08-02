import unittest

from pi_agent_sdk.mcp import create_pi_mcp_server, tool
from pi_agent_sdk.mcp_runtime import ToolRegistry, _load_manifest


@tool("greet", "Greet a user", {"name": str})
async def _greet(args: dict) -> dict:
    return {"content": [{"type": "text", "text": f"Hello, {args['name']}!"}]}


@tool("add", "Add two numbers", {"a": float, "b": float})
def _add(args: dict) -> dict:
    return {"sum": args["a"] + args["b"]}


@tool("boom", "Always fails", {})
async def _boom(args: dict) -> dict:
    raise RuntimeError("kaboom")


class TestToolDecorator(unittest.TestCase):
    def test_simple_schema_conversion(self) -> None:
        self.assertEqual(
            _greet.input_schema,
            {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
        )

    def test_import_path_requires_module_level_function(self) -> None:
        @tool("nested", "not importable", {})
        def _local(args: dict) -> dict:
            return {}

        with self.assertRaises(ValueError):
            _ = _local.import_path


class TestToolRegistryEndToEnd(unittest.IsolatedAsyncioTestCase):
    async def test_manifest_roundtrip_and_tool_call(self) -> None:
        config = create_pi_mcp_server("test-tools", [_greet, _add])
        manifest = _load_manifest(config.args[-1])
        self.assertEqual(manifest["name"], "test-tools")
        self.assertEqual({t["name"] for t in manifest["tools"]}, {"greet", "add"})

        registry = ToolRegistry(manifest)
        listed = {t["name"] for t in registry.list_tools()}
        self.assertEqual(listed, {"greet", "add"})

        greet_result = await registry.call_tool("greet", {"name": "Ada"})
        self.assertEqual(greet_result["content"][0]["text"], "Hello, Ada!")
        self.assertFalse(greet_result.get("isError", False))

        add_result = await registry.call_tool("add", {"a": 2, "b": 3})
        self.assertFalse(add_result["isError"])

    async def test_unknown_tool_reports_error_not_exception(self) -> None:
        config = create_pi_mcp_server("test-tools-2", [_greet])
        manifest = _load_manifest(config.args[-1])
        registry = ToolRegistry(manifest)
        result = await registry.call_tool("does_not_exist", {})
        self.assertTrue(result["isError"])

    async def test_tool_raising_is_caught_and_reported(self) -> None:
        config = create_pi_mcp_server("test-tools-3", [_boom])
        manifest = _load_manifest(config.args[-1])
        registry = ToolRegistry(manifest)
        result = await registry.call_tool("boom", {})
        self.assertTrue(result["isError"])
        self.assertIn("kaboom", result["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
