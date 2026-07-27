"""Session-file entry types, per `docs/session-format.md`.

Sessions are JSONL files; each line is a tree entry (`id`/`parentId`,
8-char hex ids). All entries except the header extend a common base
(`id`, `parentId`, `timestamp`).

Handles the documented v1->v2->v3 migrations defensively: Pi's own
auto-migration only runs when *Pi itself* opens a file, not this reader, so
old shapes (e.g. `hookMessage` role, pre-v3) must be tolerated here too.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Union

from pi_agent_sdk.types import AgentMessage, parse_agent_message


@dataclass(frozen=True)
class SessionHeader:
    version: int
    id: str
    timestamp: str
    cwd: str
    parentSession: str | None = None


@dataclass(frozen=True)
class SessionMessageEntry:
    id: str
    parentId: str | None
    timestamp: str
    message: AgentMessage
    type: str = "message"


@dataclass(frozen=True)
class ModelChangeEntry:
    id: str
    parentId: str | None
    timestamp: str
    provider: str
    modelId: str
    type: str = "model_change"


@dataclass(frozen=True)
class ThinkingLevelChangeEntry:
    id: str
    parentId: str | None
    timestamp: str
    thinkingLevel: str
    type: str = "thinking_level_change"


@dataclass(frozen=True)
class CompactionEntry:
    id: str
    parentId: str | None
    timestamp: str
    summary: str
    tokensBefore: int
    firstKeptEntryId: str | None = None
    retainedTail: list[AgentMessage] | None = None
    usage: Any | None = None
    details: Any | None = None
    fromHook: bool | None = None
    type: str = "compaction"


@dataclass(frozen=True)
class BranchSummaryEntry:
    id: str
    parentId: str | None
    timestamp: str
    fromId: str
    summary: str
    usage: Any | None = None
    details: Any | None = None
    fromHook: bool | None = None
    type: str = "branch_summary"


@dataclass(frozen=True)
class CustomEntry:
    """Extension state persistence. Does NOT participate in LLM context."""

    id: str
    parentId: str | None
    timestamp: str
    customType: str
    data: Any | None = None
    type: str = "custom"


@dataclass(frozen=True)
class CustomMessageEntry:
    """Extension-injected message. DOES participate in LLM context."""

    id: str
    parentId: str | None
    timestamp: str
    customType: str
    content: Any
    display: bool
    details: Any | None = None
    type: str = "custom_message"


@dataclass(frozen=True)
class LabelEntry:
    id: str
    parentId: str | None
    timestamp: str
    targetId: str
    label: str | None = None
    type: str = "label"


@dataclass(frozen=True)
class SessionInfoEntry:
    id: str
    parentId: str | None
    timestamp: str
    name: str
    type: str = "session_info"


@dataclass(frozen=True)
class RawEntry:
    """Fallback for an entry `type` this SDK version doesn't know about yet."""

    id: str
    parentId: str | None
    timestamp: str
    raw: dict[str, Any]
    type: str = "unknown"


SessionEntry = Union[
    SessionMessageEntry,
    ModelChangeEntry,
    ThinkingLevelChangeEntry,
    CompactionEntry,
    BranchSummaryEntry,
    CustomEntry,
    CustomMessageEntry,
    LabelEntry,
    SessionInfoEntry,
    RawEntry,
]


def parse_session_header(raw: dict[str, Any]) -> SessionHeader:
    return SessionHeader(
        version=raw.get("version", 1),
        id=raw.get("id", ""),
        timestamp=raw.get("timestamp", ""),
        cwd=raw.get("cwd", ""),
        parentSession=raw.get("parentSession"),
    )


def _fixup_v3_message_role(raw: dict[str, Any]) -> dict[str, Any]:
    """v3 renamed the `hookMessage` role to `custom`. Files never reopened by
    Pi itself (e.g. only ever read by this SDK) keep the old name."""
    if raw.get("role") == "hookMessage":
        return {**raw, "role": "custom"}
    return raw


def parse_session_entry(raw: dict[str, Any]) -> SessionEntry:
    entry_type = raw.get("type")
    entry_id = raw.get("id", "")
    parent_id = raw.get("parentId")
    timestamp = raw.get("timestamp", "")

    if entry_type == "message":
        return SessionMessageEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            message=parse_agent_message(_fixup_v3_message_role(raw["message"])),
        )
    if entry_type == "model_change":
        return ModelChangeEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            provider=raw.get("provider", ""),
            modelId=raw.get("modelId", ""),
        )
    if entry_type == "thinking_level_change":
        return ThinkingLevelChangeEntry(
            id=entry_id, parentId=parent_id, timestamp=timestamp, thinkingLevel=raw.get("thinkingLevel", "")
        )
    if entry_type == "compaction":
        retained_tail = raw.get("retainedTail")
        return CompactionEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            summary=raw.get("summary", ""),
            tokensBefore=raw.get("tokensBefore", 0),
            firstKeptEntryId=raw.get("firstKeptEntryId"),
            retainedTail=(
                [parse_agent_message(_fixup_v3_message_role(m)) for m in retained_tail]
                if retained_tail is not None
                else None
            ),
            usage=raw.get("usage"),
            details=raw.get("details"),
            fromHook=raw.get("fromHook"),
        )
    if entry_type == "branch_summary":
        return BranchSummaryEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            fromId=raw.get("fromId", ""),
            summary=raw.get("summary", ""),
            usage=raw.get("usage"),
            details=raw.get("details"),
            fromHook=raw.get("fromHook"),
        )
    if entry_type == "custom":
        return CustomEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            customType=raw.get("customType", ""),
            data=raw.get("data"),
        )
    if entry_type == "custom_message":
        return CustomMessageEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            customType=raw.get("customType", ""),
            content=raw.get("content"),
            display=raw.get("display", False),
            details=raw.get("details"),
        )
    if entry_type == "label":
        return LabelEntry(
            id=entry_id,
            parentId=parent_id,
            timestamp=timestamp,
            targetId=raw.get("targetId", ""),
            label=raw.get("label"),
        )
    if entry_type == "session_info":
        return SessionInfoEntry(
            id=entry_id, parentId=parent_id, timestamp=timestamp, name=raw.get("name", "")
        )
    return RawEntry(id=entry_id, parentId=parent_id, timestamp=timestamp, raw=raw, type=str(entry_type))
