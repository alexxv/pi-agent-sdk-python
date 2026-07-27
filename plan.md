Python SDK for the Pi coding agent
Context
You want a Python SDK for the Pi coding agent (github.com/earendil-works/pi, MIT-licensed TypeScript), built the same way Anthropic's official claude-agent-sdk-python wraps the Claude Code CLI: spawn the agent binary as a subprocess and speak a JSON-over-stdio protocol, exposing a clean async Python API on top.

Research confirmed:

Claude Agent SDK's real architecture: the actual agent loop lives inside the closed-source Claude Code CLI. Both the TS and Python SDKs are thin RPC clients — query()/ClaudeSDKClient sit on a Transport abstraction that spawns the CLI and exchanges newline-delimited JSON, with a control-request/response sub-protocol for permissions/model-changes/interrupts.
Pi is architecturally similar but fully open source, and — critically — it ships a documented RPC mode built exactly for this purpose (pi --mode rpc, JSONL over stdio), including a Python subprocess example in its own docs. This is the correct integration point; no need to reimplement Pi's engine.
A claimed pi-coding-agent-python-sdk PyPI package could not be verified (network access to pypi.org/raw.githubusercontent.com is blocked in this sandbox, and the actual earendil-works/pi monorepo — cloned and inspected locally — contains zero Python code). Proceeding as if it doesn't exist; if it does, it's an unrelated/unverified third party.
Pi's protocol was read directly from source (packages/coding-agent/docs/rpc.md, sdk.md, session-format.md, security.md, usage.md in a local clone), not secondhand summaries, and spot-checked against package.json and doc text directly.
Two real gaps exist versus Claude Agent SDK's feature set, confirmed verbatim in Pi's own docs (usage.md line 296: "It intentionally does not include built-in MCP, sub-agents, permission popups, plan mode, to-dos, or background bash"):

No per-tool permission callback. Tools execute immediately; tool_execution_start is informational only, fired after execution already began. The only real lever is a static tool allowlist at process-spawn time (--tools/--exclude-tools/--no-builtin-tools/--no-tools, confirmed in usage.md).
No custom-tool/MCP injection from a host client. Adding a tool to Pi's own tool-calling loop requires a TypeScript extension (pi.registerTool()); there's no RPC hook for a Python-side tool.
Both must be documented as honest architecture limits in the SDK's README, not hidden.

Recommended approach
Build a standalone Python package (not a forter-claude-code marketplace plugin — this is a general-purpose library with no skills/commands/agents/hooks, so the plugin manifest/telemetry/updater-dependency machinery in this repo's CLAUDE.md doesn't fit; flag this tradeoff to the user again at kickoff in case they want a thin plugin-side pointer added later).

Package: repo pi-agent-sdk-python, importable as pi_agent_sdk. Zero required third-party runtime dependencies (stdlib asyncio/subprocess/json/dataclasses only) — it needs the pi CLI binary on PATH (or an explicit path), exactly like claude-agent-sdk-python needs the Claude Code binary.

Layout
src/pi_agent_sdk/
  types.py            # AgentMessage / AgentSessionEvent dataclass unions (see mapping below)
  errors.py           # PiSDKError, PiConnectionError, PiCommandError, PiProcessExitedError
  transport/
    subprocess_cli.py # Transport ABC + SubprocessCliTransport: spawns `pi --mode rpc ...`, strict \n-delimited JSONL framing
  client/
    session.py        # PiSession: persistent client (async context manager)
    query.py           # query(): one-shot async generator, mirrors claude_agent_sdk.query
    protocol.py        # single reader loop demultiplexing response/event/extension_ui_request by `type`
    options.py         # PiSessionOptions: provider, model, cwd, tools/exclude_tools, executable path, extension_ui_handler
    extension_ui.py    # ExtensionUIHandler protocol, NullExtensionUIHandler (default, auto-cancel), CallbackExtensionUIHandler
  sessions/
    reader.py          # list_sessions(), get_session_messages(), get_tree() — pure filesystem, no live process needed
    entries.py          # SessionEntry dataclass union per session-format.md
    paths.py            # cwd -> ~/.pi/agent/sessions/--<cwd>--/ resolution
tests/
  unit/                # framing, protocol correlation, dataclass parsing — offline fixtures
  integration/          # spawns a real `pi --mode rpc`; skipped unless a `pi` binary is discoverable
examples/               # one-shot query, persistent streaming session, steer/follow_up, extension-UI callbacks, session reader
API mapping (Pi RPC → Python)
Every RPC command (prompt, steer, follow_up, abort, new_session, get_state, get_messages, set_model, cycle_model, get_available_models, set_thinking_level, cycle_thinking_level, get_available_thinking_levels, set_steering_mode, set_follow_up_mode, compact, set_auto_compaction, set_auto_retry, abort_retry, bash, abort_bash, get_session_stats, export_html, switch_session, fork, clone, get_fork_messages, get_entries, get_tree, get_last_assistant_text, set_session_name, get_commands) becomes a same-named async method on PiSession, each sending a JSON command with an internally-generated id, awaiting the correlated {"type":"response",...}, raising PiCommandError on success:false.

All 20 RPC events (agent_start … extension_error) become a discriminated dataclass union AgentSessionEvent, consumed via PiSession.subscribe() (raw stream) and a convenience receive_response() that buffers until agent_settled (Pi's completion signal, analogous to Claude SDK's ResultMessage). A single background reader task demultiplexes response vs. event vs. extension_ui_request frames by type, matching the internal pattern claude-agent-sdk-python uses.

The extension UI dialog sub-protocol (select/confirm/input/editor = blocking; notify/setStatus/setWidget/setTitle/set_editor_text = fire-and-forget) gets a pluggable ExtensionUIHandler, defaulting to auto-cancel so a headless caller never hangs.

Permission-gap mitigation (document, don't paper over)
Expose PiSessionOptions.tools / exclude_tools / no_builtin_tools / no_tools, mapping 1:1 to the real --tools/--exclude-tools/--no-builtin-tools/--no-tools CLI flags — this is the only real, enforced gate (Pi refuses to register the tool at all, vs. a callback that could be bypassed). tool_execution_* events are exposed for observability only, with the docstring stating plainly they cannot block or deny — the tool is already running by the time tool_execution_start fires. Never name anything can_use_tool or imply a Claude-SDK-style gate exists. Recommend process-level sandboxing (container/VM around the whole pi subprocess) for anything needing stronger isolation, and make the transport's executable/args configurable (e.g. executable="docker", args_prefix=[...]) so that's easy to do without the SDK implementing sandboxing itself.

Session reader (independent of a live process)
Parse ~/.pi/agent/sessions/--<cwd-with-slashes-as-dashes>--/<timestamp>_<uuid>.jsonl directly per session-format.md: typed entries (SessionHeader, SessionMessageEntry, CompactionEntry, BranchSummaryEntry, CustomEntry, CustomMessageEntry, LabelEntry, SessionInfoEntry), tree reconstruction via id/parentId, list_sessions()/get_session_messages()/get_tree() mirroring Claude SDK's list_sessions()/get_session_messages(). Must defensively handle the v1→v2→v3 field renames (e.g. hookMessage→custom) since Pi's own auto-migration only triggers when Pi itself opens a file, not this reader.

Phased build order
Transport + minimal loop: JSONL framing, SubprocessCliTransport, bare protocol.py (response correlation + event queue), enough of PiSession to prompt()/subscribe()/abort(). Verify against a real local pi --mode rpc --no-session process (install via npm install -g @earendil-works/pi-coding-agent or npx @earendil-works/pi-coding-agent --mode rpc); capture real transcripts as fixtures.
Full command surface + session reader: remaining RPC methods (raw-dict returns OK at this stage); sessions/reader.py tested against fixtures then real session files produced in step 1.
Extension UI protocol: extension_ui.py, verified against Pi's own examples/rpc-extension-ui.ts + examples/extensions/rpc-demo.ts demo pair.
MCP support: mcp_servers option, ephemeral .pi/mcp.json + -e npm:pi-mcp-extension + -a spawn logic, @tool()/create_pi_mcp_server() helpers. Verify against a real npx -y chrome-devtools-mcp@latest-style stdio server end to end, and empirically confirm the exact tool-naming convention the pinned bridge extension registers under (do not assume mcp__server__tool without checking).
Typed dataclasses everywhere + tests: convert raw dicts to the types.py unions using captured fixtures as golden data; add query(); unit tests for framing/correlation/session-parsing edge cases; integration tests gated on a discoverable pi binary.
MCP support (mirroring Claude Agent SDK's mcp_servers UX)
Pi has no built-in MCP client (confirmed verbatim above), but a real ecosystem extension bridges MCP into Pi's own pi.registerTool() mechanism — most visibly pi-mcp-extension, listed on Pi's own official package directory (pi.dev/packages/pi-mcp-extension), alongside several third-party forks (0xKobold/pi-mcp, scaryrawr/pi-mcp, ElieMessieCode/pi-mcp, nicobailon/pi-mcp-adapter, tickernelz/pi-mcp-tools) — the ecosystem is fragmented with no single canonical implementation, so the SDK should depend on one by default but keep it swappable.

Design, giving near-1:1 shape parity with claude_agent_sdk's mcp_servers option:

PiSessionOptions.mcp_servers: dict[str, McpServerConfig] — same shape Claude SDK uses: stdio servers as {"command": "npx", "args": [...], "env"?: {...}}, remote servers as {"url": "https://..."} (streamable-http/SSE). This matches the config shape pi-mcp-extension itself reads from mcp.json, so translation is close to a passthrough.
PiSessionOptions.mcp_bridge_extension: str = "npm:pi-mcp-extension" — which extension package to load, overridable to pin a version or swap forks. Loaded via Pi's -e <source> flag, which installs to a temp directory for that run only and — critically — CLI -e extensions always load regardless of project trust (confirmed in usage.md/security.md), so this part needs no trust workaround.
Config delivery: since the bridge extension reads a mcp.json file rather than accepting inline CLI config, the SDK writes an ephemeral .pi/mcp.json ({"mcpServers": {...}}) into the session's cwd before spawning, and removes it (restoring any pre-existing file of the same name, backed up first) on session close. Because .pi/mcp.json is a project-local resource, non-interactive modes ignore it by default under defaultProjectTrust: "ask" — so the SDK also passes -a/--approve for that spawn to guarantee the config actually loads. This is a real, if narrow, filesystem side effect on the caller's cwd and must be documented prominently; recommend running with a dedicated/scratch cwd for anyone who wants zero writes to a real project directory.
Tool naming: the exact naming pattern MCP-sourced tools get registered under (e.g. Claude's own mcp__<server>__<tool> convention) is not standardized across the competing Pi extensions and must be verified empirically against whichever one is pinned (Phase 1/2), not assumed from docs alone. Expose a mcp_tool_name(server, tool) -> str helper so callers building tools=[...]/exclude_tools=[...] allowlists never hardcode a separator that might differ.
Custom Python tools, via the same mechanism (this closes the earlier "no custom-tool injection from Python" gap as a side effect): provide a @tool() decorator and create_pi_mcp_server(name, tools) helper — mirroring Claude SDK's @tool()/create_sdk_mcp_server() almost exactly — that spins up a tiny Python MCP server (using the official mcp Python package) as its own stdio subprocess (python -m pi_agent_sdk.mcp_runtime <server-id>), then auto-inserts it into the same mcp_servers dict as a stdio entry pointing back at the current Python interpreter. From the developer's side this feels identical to Claude SDK's in-process custom tools; under the hood it's necessarily an extra child process, since Pi's tool-calling loop runs in a different language runtime than the Python caller and true same-process wiring across runtimes isn't possible.
Claude SDK UX parity pass (beyond MCP)
Where Pi's real capabilities allow it, mirror claude_agent_sdk naming/shape directly rather than inventing Pi-specific terms, so a developer who knows one SDK can mostly guess the other's API:

Keep option field names aligned: mcp_servers, tools/allowed_tools/exclude_tools, cwd, env, model (accept Pi's own combined "provider/model-id:thinking-level" string — Pi already parses this shape internally via resolveCliModel, so no new parsing needed, just pass it through).
query() — same one-shot async-generator entry point name and calling convention as claude_agent_sdk.query().
Persistent client class (PiSession) mirrors ClaudeSDKClient's shape: async context manager, connect()/query()/receive_messages()/receive_response()/interrupt() (→ Pi's abort())/disconnect().
Message/event dataclasses named and structured so isinstance()/structural-match usage feels the same (AssistantMessage, ToolResultMessage, etc. already named identically to Claude SDK's own types, since both ultimately follow the same Anthropic-style content-block message shape).
Document explicitly, right next to each parity point, the two places parity can't extend (no per-tool permission callback, no non-MCP custom-tool path) so users don't assume full feature equivalence.
Open questions to confirm with you before/while building
OK shipping v1 with only the static-tool-allowlist permission mitigation (no per-call gate is possible)?
Confirm the "no custom Python tools callable by Pi" limitation isn't a blocker for your intended use case.
Naming: PiSession (avoids clash with Pi's own TS AgentSession) vs. something else.
Exact ~/.pi/agent/sessions/--<cwd>--/ escaping edge cases (leading/trailing slashes, Windows paths) need empirical verification in Phase 2, not just doc-reading.
Verification
Phase 1: drive a real pi --mode rpc --no-session process from a throwaway script, confirm agent_start → message_update (text deltas) → message_end → agent_end → agent_settled are correctly demultiplexed from the prompt command's response; test abort mid-stream.
Phase 2: exercise set_model/compact/bash/fork/clone/get_entries paging against a live process; cross-check list_sessions() against files actually written under ~/.pi/agent/sessions/.
Phase 3: load Pi's own examples/extensions/rpc-demo.ts and confirm both blocking dialogs and fire-and-forget UI messages round-trip correctly, plus server-side auto-timeout behavior.
Phase 4: spawn pi --mode rpc -a -e npm:pi-mcp-extension with a written .pi/mcp.json pointing at a public stdio MCP server, confirm tools appear and are callable end to end, and that a custom Python @tool()-defined server round-trips through the same path; confirm the ephemeral file is cleaned up (and any pre-existing .pi/mcp.json restored) after the session closes.
Phase 5: full offline unit suite (pytest) plus an integration suite skipped unless pi is on PATH or PI_AGENT_SDK_TEST_BIN is set.
Critical reference files (local clone used for this research)
packages/coding-agent/docs/rpc.md — full RPC protocol spec
packages/coding-agent/docs/sdk.md — in-process TS API (naming/shape reference only)
packages/coding-agent/docs/session-format.md — JSONL session tree format
packages/coding-agent/docs/security.md / usage.md — permission/tool-flag ground truth
packages/coding-agent/package.json — confirms bin: {"pi": "dist/cli.js"}