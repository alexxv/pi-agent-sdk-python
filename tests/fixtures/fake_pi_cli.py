#!/usr/bin/env python3
"""A minimal stand-in for `pi --mode rpc`, used to smoke-test
`SubprocessCliTransport` against a *real* OS subprocess and real stdio pipes
without needing the actual `pi` binary (unavailable in this environment --
see the package README).

Speaks just enough of docs/rpc.md to be useful:
- `prompt` -> `{"success": true}` response, then `agent_start`/
  `agent_settled` events (echoing the message text via a `message_end` event
  in between so callers can check message parsing end to end).
- `abort` -> `{"success": true}` response.
- anything else -> `{"success": false, "error": "unsupported in fake CLI"}`.

Framing matches the real thing: JSONL, `\n`-only delimiter.
"""

import json
import sys


def _write(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        command = json.loads(line)
        cmd_type = command.get("type")
        cmd_id = command.get("id")

        if cmd_type == "prompt":
            _write({"id": cmd_id, "type": "response", "command": "prompt", "success": True})
            _write({"type": "agent_start"})
            _write(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": f"echo: {command.get('message', '')}"}],
                        "provider": "fake",
                        "model": "fake-model",
                        "api": "fake",
                        "usage": {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0, "cost": {}},
                        "stopReason": "stop",
                        "timestamp": 1,
                    },
                }
            )
            _write({"type": "agent_settled"})
        elif cmd_type == "abort":
            _write({"id": cmd_id, "type": "response", "command": "abort", "success": True})
        else:
            _write(
                {
                    "id": cmd_id,
                    "type": "response",
                    "command": cmd_type,
                    "success": False,
                    "error": "unsupported in fake CLI",
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
