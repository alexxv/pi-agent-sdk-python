"""cwd -> session directory resolution, per `docs/session-format.md`:

    ~/.pi/agent/sessions/--<path>--/<timestamp>_<uuid>.jsonl

where `<path>` is the working directory with `/` replaced by `-`.

The doc prose doesn't spell out edge cases (leading/trailing slashes,
Windows drive letters/backslashes, symlinked cwd) -- `encode_cwd_for_session_dir`
implements the literal rule given and should be checked against directories
Pi itself actually creates before relying on it for anything destructive.
"""

from __future__ import annotations

import os
from pathlib import Path


def default_agent_dir() -> Path:
    override = os.environ.get("PI_AGENT_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".pi" / "agent"


def encode_cwd_for_session_dir(cwd: str) -> str:
    """Replace `/` with `-`, per the documented rule.

    Not yet verified against real Pi-created directories for edge cases
    (leading/trailing slash, Windows paths) -- see module docstring.
    """
    return cwd.replace("/", "-").replace("\\", "-")


def session_dir_for_cwd(cwd: str | Path, agent_dir: Path | None = None) -> Path:
    agent_dir = agent_dir or default_agent_dir()
    cwd_str = str(Path(cwd).resolve())
    return agent_dir / "sessions" / f"--{encode_cwd_for_session_dir(cwd_str)}--"


def sessions_root(agent_dir: Path | None = None) -> Path:
    return (agent_dir or default_agent_dir()) / "sessions"
