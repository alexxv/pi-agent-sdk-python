"""Parse `~/.pi/agent/sessions/**/*.jsonl` directly, independent of any live
`pi` process -- mirrors `claude_agent_sdk`'s `list_sessions()`/
`get_session_messages()` helpers.

Approximations worth knowing about (documented per-function below):
- `leaf_id` is taken as the last entry in file append order. Pi's own
  `SessionManager.getLeafId()` is a tracked pointer, not purely derived from
  file content; for a static/closed file this is the right answer in the
  common case but may not be if a caller branched backward with `/tree` and
  added nothing new afterward. Not verified against a live process.
- `get_session_messages(follow_branch=True)` implements a simplified version
  of `buildContextEntries()`/`buildSessionContext()` from `session-format.md`
  (compaction + retainedTail/firstKeptEntryId handling), not the full
  algorithm -- validate against real multi-branch session files before
  relying on it for anything beyond the common linear-history case.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pi_agent_sdk.sessions.entries import (
    CompactionEntry,
    SessionEntry,
    SessionHeader,
    SessionInfoEntry,
    SessionMessageEntry,
    parse_session_entry,
    parse_session_header,
)
from pi_agent_sdk.sessions.paths import default_agent_dir, sessions_root
from pi_agent_sdk.types import AgentMessage


@dataclass(frozen=True)
class TreeNode:
    entry: SessionEntry
    children: list["TreeNode"] = field(default_factory=list)


@dataclass
class ParsedSession:
    path: Path
    header: SessionHeader
    entries: list[SessionEntry]

    def entries_by_id(self) -> dict[str, SessionEntry]:
        return {e.id: e for e in self.entries}

    def leaf_id(self) -> str | None:
        return self.entries[-1].id if self.entries else None

    def get_entry(self, entry_id: str) -> SessionEntry | None:
        return self.entries_by_id().get(entry_id)

    def get_branch(self, from_id: str | None = None) -> list[SessionEntry]:
        """Walk from `from_id` (default: current leaf) to the root, returned root-first."""
        by_id = self.entries_by_id()
        start_id = from_id or self.leaf_id()
        chain: list[SessionEntry] = []
        current_id = start_id
        seen: set[str] = set()
        while current_id is not None and current_id not in seen:
            entry = by_id.get(current_id)
            if entry is None:
                break
            seen.add(current_id)
            chain.append(entry)
            current_id = entry.parentId
        chain.reverse()
        return chain

    def get_tree(self) -> list[TreeNode]:
        by_id = self.entries_by_id()
        children_of: dict[str | None, list[SessionEntry]] = {}
        for entry in self.entries:
            children_of.setdefault(entry.parentId, []).append(entry)

        def build(entry: SessionEntry) -> TreeNode:
            return TreeNode(entry=entry, children=[build(c) for c in children_of.get(entry.id, [])])

        roots = [e for e in self.entries if e.parentId is None or e.parentId not in by_id]
        return [build(r) for r in roots]

    def get_session_name(self) -> str | None:
        name = None
        for entry in self.entries:
            if isinstance(entry, SessionInfoEntry):
                name = entry.name
        return name


def read_session_file(path: str | Path) -> ParsedSession:
    path = Path(path)
    header: SessionHeader | None = None
    entries: list[SessionEntry] = []

    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh):
            line = raw_line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                if line_no == 0:
                    raise
                # A concurrent writer (a live `pi` process) can leave a
                # partial trailing line -- skip it rather than fail the
                # whole read. Only ever a risk for the last line in practice.
                continue
            if raw.get("type") == "session" and header is None:
                header = parse_session_header(raw)
                continue
            entries.append(parse_session_entry(raw))

    if header is None:
        raise ValueError(f"{path}: missing session header (first line with type=='session')")

    return ParsedSession(path=path, header=header, entries=entries)


@dataclass(frozen=True)
class SessionSummary:
    path: Path
    session_id: str
    cwd: str
    created_timestamp: str
    name: str | None
    message_count: int
    leaf_id: str | None


def _summarize(path: Path) -> SessionSummary | None:
    try:
        parsed = read_session_file(path)
    except (ValueError, OSError, json.JSONDecodeError):
        return None
    message_count = sum(1 for e in parsed.entries if isinstance(e, SessionMessageEntry))
    return SessionSummary(
        path=path,
        session_id=parsed.header.id,
        cwd=parsed.header.cwd,
        created_timestamp=parsed.header.timestamp,
        name=parsed.get_session_name(),
        message_count=message_count,
        leaf_id=parsed.leaf_id(),
    )


def list_sessions(cwd: str | Path | None = None, agent_dir: Path | None = None) -> list[SessionSummary]:
    """List sessions for a single working directory (defaults to the current one)."""
    from pi_agent_sdk.sessions.paths import session_dir_for_cwd

    directory = session_dir_for_cwd(cwd or Path.cwd(), agent_dir)
    if not directory.is_dir():
        return []
    summaries = [_summarize(p) for p in sorted(directory.glob("*.jsonl"))]
    return [s for s in summaries if s is not None]


def list_all_sessions(agent_dir: Path | None = None) -> list[SessionSummary]:
    """List sessions across every project directory `pi` has ever run in."""
    root = sessions_root(agent_dir or default_agent_dir())
    if not root.is_dir():
        return []
    summaries: list[SessionSummary] = []
    for project_dir in sorted(root.iterdir()):
        if not project_dir.is_dir():
            continue
        for jsonl_path in sorted(project_dir.glob("*.jsonl")):
            summary = _summarize(jsonl_path)
            if summary is not None:
                summaries.append(summary)
    return summaries


def get_session_info(path: str | Path) -> SessionSummary:
    parsed = read_session_file(path)
    summary = _summarize(Path(path))
    if summary is None:  # pragma: no cover - read_session_file above would already have raised
        raise ValueError(f"could not summarize session at {path}")
    return summary


def get_tree(path: str | Path) -> list[TreeNode]:
    return read_session_file(path).get_tree()


def get_session_messages(path: str | Path, follow_branch: bool = True) -> list[AgentMessage]:
    """Return the active-branch message list for a session file.

    See module docstring for the ways this simplifies Pi's own
    `buildContextEntries()`/`buildSessionContext()` algorithm.
    """
    parsed = read_session_file(path)

    if not follow_branch:
        return [e.message for e in parsed.entries if isinstance(e, SessionMessageEntry)]

    branch = parsed.get_branch()

    # Find the last compaction entry on the path, if any, and only include
    # entries from that point forward (plus the compaction's own summary/
    # retained tail), per the documented "Context Building" behavior.
    last_compaction_index = None
    for i, entry in enumerate(branch):
        if isinstance(entry, CompactionEntry):
            last_compaction_index = i

    messages: list[AgentMessage] = []
    if last_compaction_index is not None:
        compaction = branch[last_compaction_index]
        assert isinstance(compaction, CompactionEntry)
        from pi_agent_sdk.types import CompactionSummaryMessage

        messages.append(
            CompactionSummaryMessage(
                summary=compaction.summary,
                tokensBefore=compaction.tokensBefore,
                timestamp=0,
            )
        )
        if compaction.retainedTail is not None:
            messages.extend(compaction.retainedTail)
            remaining = branch[last_compaction_index + 1 :]
        elif compaction.firstKeptEntryId is not None:
            # Include entries from firstKeptEntryId up to (excluding) the
            # compaction entry itself, then everything after it.
            kept_start = next(
                (i for i, e in enumerate(branch) if e.id == compaction.firstKeptEntryId), None
            )
            kept = branch[kept_start:last_compaction_index] if kept_start is not None else []
            messages.extend(
                e.message for e in kept if isinstance(e, SessionMessageEntry)
            )
            remaining = branch[last_compaction_index + 1 :]
        else:
            remaining = branch[last_compaction_index + 1 :]
        messages.extend(e.message for e in remaining if isinstance(e, SessionMessageEntry))
    else:
        messages.extend(e.message for e in branch if isinstance(e, SessionMessageEntry))

    return messages
