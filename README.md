# pi-agent-sdk

A Python SDK for the [Pi coding agent](https://github.com/earendil-works/pi), built the same way
Anthropic's official `claude-agent-sdk` wraps the Claude Code CLI: spawn the agent binary as a
subprocess, speak its documented wire protocol, expose a clean async Python API on top.

Pi already ships a protocol designed for exactly this — [RPC mode](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/rpc.md)
(`pi --mode rpc`, JSONL over stdio) — including a Python subprocess example in its own docs. This
package is a full-featured client for that protocol, not a reimplementation of Pi's engine.

```python
import asyncio
from pi_agent_sdk import query, PiSessionOptions


async def main():
    async for event in query("What files are in this directory?", PiSessionOptions(tools=["read", "bash"])):
        print(event)


asyncio.run(main())
```

## Requirements

- Python 3.10+
- The `pi` CLI on `PATH` (`npm install -g @earendil-works/pi-coding-agent`), or an explicit path via
  `PiSessionOptions.executable`
- No required third-party Python dependencies for the core SDK

## Status

**Built without a live `pi` install available** (this environment has no npm registry / PyPI access).
Everything that can be verified offline has been: JSONL framing, protocol demultiplexing, message/event
parsing (using shapes taken verbatim from `docs/rpc.md`), session-file parsing (against hand-built
fixtures matching `docs/session-format.md`), MCP config plumbing, and `SubprocessCliTransport` against a
small fake stand-in CLI (`tests/fixtures/fake_pi_cli.py`) that exercises real OS process spawning and
stdio pipes. **Not yet verified against the real `pi` binary or a real `pi-mcp-extension` install** —
run `pytest tests/integration -m integration` (with `pi` installed and reachable) before depending on
this in production, and see "Open verification items" below.

## Two things Claude Agent SDK has that Pi genuinely does not

Pi's own docs state directly (`docs/usage.md`): *"It intentionally does not include built-in MCP,
sub-agents, permission popups, plan mode, to-dos, or background bash."* Two of those gaps matter enough
to call out explicitly rather than paper over:

### 1. No per-tool permission callback

There is no `can_use_tool`-style hook in Pi's RPC protocol. `tool_execution_start` fires only *after*
the tool has already begun running — by the time you see it, it's too late to deny the call. There is
no "may I proceed?" event to answer.

The only real mitigation is a **static tool allowlist at process-spawn time**, enforced by Pi refusing
to register the tool at all rather than a callback that could be bypassed:

```python
PiSessionOptions(tools=["read", "grep", "find", "ls"])  # this process literally cannot write/edit/bash
```

Maps 1:1 to real CLI flags: `tools`/`exclude_tools`/`no_builtin_tools`/`no_tools` →
`--tools`/`--exclude-tools`/`--no-builtin-tools`/`--no-tools`. `tool_execution_start/update/end` events
are still exposed for observability, but they cannot block or deny anything.

For anything stronger, run the whole `pi` subprocess inside a container/VM — `PiSessionOptions.executable`/
`args_prefix` are configurable specifically so this is easy (e.g.
`executable="docker", args_prefix=["run", "--rm", "-i", "my-pi-image", "pi"]`) without the SDK needing to
implement sandboxing itself.

### 2. No custom-tool injection without MCP

Registering a tool into Pi's own tool-calling loop requires a TypeScript extension
(`pi.registerTool()`) — there's no RPC hook for a Python-side tool. `create_pi_mcp_server()`/`@tool()`
close this gap by routing custom Python tools through the same MCP bridge used for external MCP
servers (see below), at the cost of an extra child process — Pi's tool loop runs in a different
language runtime (Node/Bun) than your Python process, so there's no way to wire the two together
in-process the way `claude_agent_sdk.create_sdk_mcp_server()` can within a single Node process.

## MCP support

Pi has no built-in MCP client, but a community extension bridges MCP servers into Pi's own
`pi.registerTool()` mechanism — **[`pi-mcp-extension`](https://pi.dev/packages/pi-mcp-extension)**,
the one listed on Pi's official package directory (several third-party forks exist too:
`0xKobold/pi-mcp`, `scaryrawr/pi-mcp`, `ElieMessieCode/pi-mcp`, `nicobailon/pi-mcp-adapter`,
`tickernelz/pi-mcp-tools` — the ecosystem is fragmented, with no single canonical implementation).

```python
from pi_agent_sdk import PiSessionOptions, StdioMcpServerConfig

options = PiSessionOptions(
    mcp_servers={
        "chrome-devtools": StdioMcpServerConfig(command="npx", args=["-y", "chrome-devtools-mcp@latest"]),
    },
)
```

Same shape as `claude_agent_sdk`'s `mcp_servers` option (stdio: `command`/`args`/`env`; remote:
`UrlMcpServerConfig(url=...)`). Under the hood:

- `PiSessionOptions.mcp_bridge_extension` (default `"npm:pi-mcp-extension"`) is loaded via Pi's
  `-e <source>` flag, which installs to a temp directory for that run only and **always loads
  regardless of project trust** — no workaround needed for the extension itself.
- Since the bridge extension reads its server list from an `mcp.json` file rather than accepting
  inline CLI config, the SDK writes an **ephemeral `<cwd>/.pi/mcp.json`** for the session's lifetime,
  restoring whatever was there before (or removing what it created) on close — backing up any
  pre-existing file first, never overwriting it permanently. Because `.pi/mcp.json` is a project-local
  resource, non-interactive modes ignore it by default under `defaultProjectTrust: "ask"`, so the SDK
  also passes `--approve` for that spawn to guarantee the config actually loads.
  **This is a real, narrow filesystem side effect on your `cwd`** — use a dedicated/scratch `cwd` if you
  want zero writes to a real project directory.
- The exact naming convention MCP-sourced tools get registered under (e.g. Claude's own
  `mcp__<server>__<tool>`) is **not standardized** across the competing Pi extensions and hasn't been
  verified against a live process — use `mcp_tool_name(server, tool)` rather than hardcoding a
  separator, and confirm empirically before relying on it in `tools=`/`exclude_tools=` allowlists.

### Custom Python tools

```python
from pi_agent_sdk import tool, create_pi_mcp_server


@tool("get_status", "Get system status", {})  # must be module-level, not a closure
async def get_status(args: dict) -> dict:
    return {"content": [{"type": "text", "text": "all systems nominal"}]}


options = PiSessionOptions(mcp_servers={"mytools": create_pi_mcp_server("mytools", [get_status])})
```

`create_pi_mcp_server()` writes a small manifest and points Pi at
`python -m pi_agent_sdk.mcp_runtime <manifest>`, which re-imports each tool by `module:qualname` in its
own subprocess and serves them over a minimal, dependency-free MCP-over-stdio implementation
(`initialize`/`tools/list`/`tools/call` only — no resources/prompts/sampling). This is why `@tool()`
functions must be defined at module level: a fresh subprocess needs to `importlib.import_module()` them,
not receive a pickled closure.

## API overview

Mirrors `claude_agent_sdk` naming/shape wherever Pi's real capabilities allow it:

- `query(prompt, options)` — one-shot async generator, fresh process per call.
- `PiSession` — persistent client, async context manager: `connect()`/`prompt()`/`steer()`/
  `follow_up()`/`abort()` (Claude SDK's `interrupt()`)/`subscribe()`/`receive_response()`/`disconnect()`,
  plus the full RPC command surface (`set_model`, `compact`, `bash`, `fork`, `get_entries`, ...).
- `AgentMessage`/`AgentSessionEvent` — typed dataclass unions for every message role and RPC event,
  with a `Raw*` fallback member so parsing never raises on a message/event type this version doesn't
  know about yet.
- `list_sessions()`/`get_session_messages()`/`get_session_info()` — read `~/.pi/agent/sessions/**/*.jsonl`
  directly, independent of any live process.
- `ExtensionUIHandler`/`CallbackExtensionUIHandler` — answer an extension's `select`/`confirm`/`input`/
  `editor` dialogs from Python; defaults to auto-cancel so headless use never hangs on stdin.

## Known gaps / open verification items

- `SessionMessage` timestamp formats are used as documented (`AgentMessage.timestamp` is epoch ms;
  session entry `timestamp` is an ISO string) — not cross-checked against real files.
- `~/.pi/agent/sessions/--<cwd>--/` encoding is implemented per the literal documented rule
  (`/` → `-`), including the surprising three-leading-dashes case for absolute paths — not checked
  against directories a real `pi` process creates.
- `AssistantMessageEvent`'s `thinking_*`/`toolcall_*` delta shapes are inferred by symmetry with the
  documented `text_*` variants, not observed directly.
- `get_session_messages()`'s branch/compaction handling is a simplified version of Pi's own
  `buildContextEntries()`/`buildSessionContext()` — validated against hand-built fixtures for the common
  cases (linear history, branching, compaction with `retainedTail`), not against real multi-branch files.
- MCP tool naming convention, and the full custom-tool round trip through `pi-mcp-extension`, need a
  live-process check (see `tests/integration/test_live_pi.py`).

## Development

Requires [uv](https://docs.astral.sh/uv/). Optional: [just](https://github.com/casey/just).

```bash
uv sync                          # create .venv + install dev tools
just test                        # unit tests (integration marker excluded)
just lint && just typecheck      # ruff + ty
just test-integration            # needs a real `pi` on PATH
just build                       # sdist + wheel
```

Without `just`, the same commands are `uv run pytest`, `uv run ruff check .`, `uv run ty check`, etc.
See [CONTRIBUTING.md](CONTRIBUTING.md) and the tooling research note at
[`docs/research/python-repo-tooling.md`](docs/research/python-repo-tooling.md).

