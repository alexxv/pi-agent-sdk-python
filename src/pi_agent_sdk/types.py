"""Typed dataclasses for Pi's RPC message and event shapes.

Shapes are taken directly from `packages/coding-agent/docs/rpc.md` and
`session-format.md` in the earendil-works/pi repo. Where the docs show an
exact example (e.g. `text_delta`), the dataclass fields match it. Where a
shape is inferred by symmetry with a documented sibling (e.g. `thinking_delta`
inferred from `text_delta`) rather than observed directly, it's noted in a
comment -- verify empirically against a live `pi` process before relying on
those specific fields.

Every union has a `Raw*` fallback member so forward-compatible parsing never
raises on an event/message type this version of the SDK doesn't know about
yet -- Pi is under active development and adds fields/variants over time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Union

# ---------------------------------------------------------------------------
# Content blocks
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TextContent:
    text: str
    type: Literal["text"] = "text"


@dataclass(frozen=True)
class ImageContent:
    data: str
    mimeType: str
    type: Literal["image"] = "image"


@dataclass(frozen=True)
class ThinkingContent:
    thinking: str
    type: Literal["thinking"] = "thinking"


@dataclass(frozen=True)
class ToolCallContent:
    id: str
    name: str
    arguments: dict[str, Any]
    type: Literal["toolCall"] = "toolCall"


Content = Union[TextContent, ImageContent, ThinkingContent, ToolCallContent]


def parse_content(raw: dict[str, Any]) -> Content:
    kind = raw.get("type")
    if kind == "text":
        return TextContent(text=raw["text"])
    if kind == "image":
        return ImageContent(data=raw["data"], mimeType=raw["mimeType"])
    if kind == "thinking":
        return ThinkingContent(thinking=raw["thinking"])
    if kind == "toolCall":
        return ToolCallContent(id=raw["id"], name=raw["name"], arguments=raw.get("arguments", {}))
    raise ValueError(f"unknown content block type: {kind!r}")


def parse_content_list(raw: list[dict[str, Any]] | str) -> str | list[Content]:
    if isinstance(raw, str):
        return raw
    return [parse_content(item) for item in raw]


# ---------------------------------------------------------------------------
# Usage / cost / model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Cost:
    input: float
    output: float
    cacheRead: float
    cacheWrite: float
    total: float | None = None


@dataclass(frozen=True)
class Usage:
    input: int
    output: int
    cacheRead: int
    cacheWrite: int
    totalTokens: int
    cost: Cost


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    api: str
    provider: str
    baseUrl: str
    reasoning: bool
    input: list[str]
    contextWindow: int
    maxTokens: int
    cost: Cost


def parse_usage(raw: dict[str, Any] | None) -> Usage | None:
    if raw is None:
        return None
    cost_raw = raw.get("cost", {})
    return Usage(
        input=raw["input"],
        output=raw["output"],
        cacheRead=raw["cacheRead"],
        cacheWrite=raw["cacheWrite"],
        totalTokens=raw.get("totalTokens", raw.get("total", 0)),
        cost=Cost(
            input=cost_raw.get("input", 0),
            output=cost_raw.get("output", 0),
            cacheRead=cost_raw.get("cacheRead", 0),
            cacheWrite=cost_raw.get("cacheWrite", 0),
            total=cost_raw.get("total"),
        ),
    )


def parse_model(raw: dict[str, Any]) -> Model:
    cost_raw = raw.get("cost", {})
    return Model(
        id=raw["id"],
        name=raw["name"],
        api=raw["api"],
        provider=raw["provider"],
        baseUrl=raw.get("baseUrl", ""),
        reasoning=raw.get("reasoning", False),
        input=raw.get("input", []),
        contextWindow=raw.get("contextWindow", 0),
        maxTokens=raw.get("maxTokens", 0),
        cost=Cost(
            input=cost_raw.get("input", 0),
            output=cost_raw.get("output", 0),
            cacheRead=cost_raw.get("cacheRead", 0),
            cacheWrite=cost_raw.get("cacheWrite", 0),
            total=cost_raw.get("total"),
        ),
    )


@dataclass(frozen=True)
class Attachment:
    id: str
    type: str
    fileName: str
    mimeType: str
    size: int
    content: str
    extractedText: str | None = None
    preview: str | None = None


# ---------------------------------------------------------------------------
# AgentMessage union (session content)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class UserMessage:
    content: str | list[Content]
    timestamp: int
    attachments: list[Attachment] = field(default_factory=list)
    role: Literal["user"] = "user"


@dataclass(frozen=True)
class AssistantMessage:
    content: list[Content]
    api: str
    provider: str
    model: str
    usage: Usage
    stopReason: Literal["stop", "length", "toolUse", "error", "aborted"]
    timestamp: int
    errorMessage: str | None = None
    role: Literal["assistant"] = "assistant"


@dataclass(frozen=True)
class ToolResultMessage:
    toolCallId: str
    toolName: str
    content: list[Content]
    isError: bool
    timestamp: int
    details: Any | None = None
    usage: Usage | None = None
    role: Literal["toolResult"] = "toolResult"


@dataclass(frozen=True)
class BashExecutionMessage:
    command: str
    output: str
    exitCode: int | None
    cancelled: bool
    truncated: bool
    timestamp: int
    fullOutputPath: str | None = None
    excludeFromContext: bool = False
    role: Literal["bashExecution"] = "bashExecution"


@dataclass(frozen=True)
class CustomMessage:
    customType: str
    content: str | list[Content]
    display: bool
    timestamp: int
    details: Any | None = None
    role: Literal["custom"] = "custom"


@dataclass(frozen=True)
class BranchSummaryMessage:
    summary: str
    fromId: str
    timestamp: int
    role: Literal["branchSummary"] = "branchSummary"


@dataclass(frozen=True)
class CompactionSummaryMessage:
    summary: str
    tokensBefore: int
    timestamp: int
    role: Literal["compactionSummary"] = "compactionSummary"


@dataclass(frozen=True)
class RawMessage:
    """Fallback for a `role` this SDK version doesn't know about yet."""

    raw: dict[str, Any]
    role: str = "unknown"


AgentMessage = Union[
    UserMessage,
    AssistantMessage,
    ToolResultMessage,
    BashExecutionMessage,
    CustomMessage,
    BranchSummaryMessage,
    CompactionSummaryMessage,
    RawMessage,
]


def parse_agent_message(raw: dict[str, Any]) -> AgentMessage:
    role = raw.get("role")
    if role == "user":
        return UserMessage(
            content=parse_content_list(raw["content"]),
            timestamp=raw["timestamp"],
            attachments=[Attachment(**a) for a in raw.get("attachments", [])],
        )
    if role == "assistant":
        usage = parse_usage(raw.get("usage")) or parse_usage(
            {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "totalTokens": 0}
        )
        assert usage is not None
        return AssistantMessage(
            content=[parse_content(c) for c in raw["content"]],
            api=raw.get("api", ""),
            provider=raw.get("provider", ""),
            model=raw.get("model", ""),
            usage=usage,
            stopReason=raw.get("stopReason", "stop"),
            errorMessage=raw.get("errorMessage"),
            timestamp=raw["timestamp"],
        )
    if role == "toolResult":
        return ToolResultMessage(
            toolCallId=raw["toolCallId"],
            toolName=raw["toolName"],
            content=[parse_content(c) for c in raw["content"]],
            isError=raw.get("isError", False),
            timestamp=raw["timestamp"],
            details=raw.get("details"),
            usage=parse_usage(raw.get("usage")),
        )
    if role == "bashExecution":
        return BashExecutionMessage(
            command=raw["command"],
            output=raw.get("output", ""),
            exitCode=raw.get("exitCode"),
            cancelled=raw.get("cancelled", False),
            truncated=raw.get("truncated", False),
            fullOutputPath=raw.get("fullOutputPath"),
            excludeFromContext=raw.get("excludeFromContext", False),
            timestamp=raw["timestamp"],
        )
    if role == "custom":
        return CustomMessage(
            customType=raw.get("customType", ""),
            content=parse_content_list(raw.get("content", "")),
            display=raw.get("display", False),
            details=raw.get("details"),
            timestamp=raw["timestamp"],
        )
    if role == "branchSummary":
        return BranchSummaryMessage(
            summary=raw.get("summary", ""), fromId=raw.get("fromId", ""), timestamp=raw["timestamp"]
        )
    if role == "compactionSummary":
        return CompactionSummaryMessage(
            summary=raw.get("summary", ""),
            tokensBefore=raw.get("tokensBefore", 0),
            timestamp=raw["timestamp"],
        )
    return RawMessage(raw=raw, role=str(role))


# ---------------------------------------------------------------------------
# Compaction result (shared by `compact` command response and
# `compaction_end` event)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CompactionResult:
    summary: str
    tokensBefore: int
    estimatedTokensAfter: int | None = None
    firstKeptEntryId: str | None = None
    usage: Usage | None = None
    details: Any | None = None


def parse_compaction_result(raw: dict[str, Any] | None) -> CompactionResult | None:
    if raw is None:
        return None
    return CompactionResult(
        summary=raw.get("summary", ""),
        tokensBefore=raw.get("tokensBefore", 0),
        estimatedTokensAfter=raw.get("estimatedTokensAfter"),
        firstKeptEntryId=raw.get("firstKeptEntryId"),
        usage=parse_usage(raw.get("usage")),
        details=raw.get("details"),
    )


# ---------------------------------------------------------------------------
# assistantMessageEvent (message_update streaming deltas)
#
# Only start/text_*/done/error are shown verbatim in rpc.md. thinking_* and
# toolcall_* fields are inferred by symmetry with text_* and have NOT been
# observed directly -- verify against a live process before depending on
# exact field names for those four.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StartEvt:
    partial: dict[str, Any]
    type: Literal["start"] = "start"


@dataclass(frozen=True)
class TextStartEvt:
    contentIndex: int
    partial: dict[str, Any]
    type: Literal["text_start"] = "text_start"


@dataclass(frozen=True)
class TextDeltaEvt:
    contentIndex: int
    delta: str
    partial: dict[str, Any]
    type: Literal["text_delta"] = "text_delta"


@dataclass(frozen=True)
class TextEndEvt:
    contentIndex: int
    content: str
    partial: dict[str, Any]
    type: Literal["text_end"] = "text_end"


@dataclass(frozen=True)
class ThinkingStartEvt:
    contentIndex: int
    partial: dict[str, Any]
    type: Literal["thinking_start"] = "thinking_start"


@dataclass(frozen=True)
class ThinkingDeltaEvt:
    contentIndex: int
    delta: str
    partial: dict[str, Any]
    type: Literal["thinking_delta"] = "thinking_delta"


@dataclass(frozen=True)
class ThinkingEndEvt:
    contentIndex: int
    content: str
    partial: dict[str, Any]
    type: Literal["thinking_end"] = "thinking_end"


@dataclass(frozen=True)
class ToolcallStartEvt:
    contentIndex: int
    partial: dict[str, Any]
    type: Literal["toolcall_start"] = "toolcall_start"


@dataclass(frozen=True)
class ToolcallDeltaEvt:
    contentIndex: int
    delta: str
    partial: dict[str, Any]
    type: Literal["toolcall_delta"] = "toolcall_delta"


@dataclass(frozen=True)
class ToolcallEndEvt:
    contentIndex: int
    toolCall: dict[str, Any]
    partial: dict[str, Any]
    type: Literal["toolcall_end"] = "toolcall_end"


@dataclass(frozen=True)
class DoneEvt:
    reason: Literal["stop", "length", "toolUse"]
    type: Literal["done"] = "done"


@dataclass(frozen=True)
class ErrorEvt:
    reason: Literal["aborted", "error"]
    type: Literal["error"] = "error"
    errorMessage: str | None = None


@dataclass(frozen=True)
class RawAssistantMessageEvent:
    raw: dict[str, Any]
    type: str = "unknown"


AssistantMessageEvent = Union[
    StartEvt,
    TextStartEvt,
    TextDeltaEvt,
    TextEndEvt,
    ThinkingStartEvt,
    ThinkingDeltaEvt,
    ThinkingEndEvt,
    ToolcallStartEvt,
    ToolcallDeltaEvt,
    ToolcallEndEvt,
    DoneEvt,
    ErrorEvt,
    RawAssistantMessageEvent,
]

_ASSISTANT_EVENT_TYPES: dict[str, type] = {
    "start": StartEvt,
    "text_start": TextStartEvt,
    "text_delta": TextDeltaEvt,
    "text_end": TextEndEvt,
    "thinking_start": ThinkingStartEvt,
    "thinking_delta": ThinkingDeltaEvt,
    "thinking_end": ThinkingEndEvt,
    "toolcall_start": ToolcallStartEvt,
    "toolcall_delta": ToolcallDeltaEvt,
    "toolcall_end": ToolcallEndEvt,
    "done": DoneEvt,
    "error": ErrorEvt,
}


def parse_assistant_message_event(raw: dict[str, Any]) -> AssistantMessageEvent:
    kind = raw.get("type")
    cls = _ASSISTANT_EVENT_TYPES.get(kind or "")
    if cls is None:
        return RawAssistantMessageEvent(raw=raw, type=str(kind))
    kwargs = {k: v for k, v in raw.items() if k != "type"}
    try:
        event = cls(**kwargs)
    except TypeError:
        # Unexpected/extra fields from a newer pi version -- degrade gracefully.
        return RawAssistantMessageEvent(raw=raw, type=str(kind))
    return event  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# AgentSessionEvent union (the `subscribe()` stream)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AgentStartEvent:
    type: Literal["agent_start"] = "agent_start"


@dataclass(frozen=True)
class AgentEndEvent:
    messages: list[AgentMessage]
    willRetry: bool
    type: Literal["agent_end"] = "agent_end"


@dataclass(frozen=True)
class AgentSettledEvent:
    type: Literal["agent_settled"] = "agent_settled"


@dataclass(frozen=True)
class TurnStartEvent:
    type: Literal["turn_start"] = "turn_start"


@dataclass(frozen=True)
class TurnEndEvent:
    message: AgentMessage
    toolResults: list[AgentMessage]
    type: Literal["turn_end"] = "turn_end"


@dataclass(frozen=True)
class MessageStartEvent:
    message: AgentMessage
    type: Literal["message_start"] = "message_start"


@dataclass(frozen=True)
class MessageUpdateEvent:
    message: AgentMessage
    assistantMessageEvent: AssistantMessageEvent
    type: Literal["message_update"] = "message_update"


@dataclass(frozen=True)
class MessageEndEvent:
    message: AgentMessage
    type: Literal["message_end"] = "message_end"


@dataclass(frozen=True)
class BashExecutionUpdateEvent:
    delta: str
    id: str | None = None
    type: Literal["bash_execution_update"] = "bash_execution_update"


@dataclass(frozen=True)
class ToolExecutionStartEvent:
    toolCallId: str
    toolName: str
    args: dict[str, Any]
    type: Literal["tool_execution_start"] = "tool_execution_start"


@dataclass(frozen=True)
class ToolExecutionUpdateEvent:
    toolCallId: str
    toolName: str
    args: dict[str, Any]
    partialResult: dict[str, Any]
    type: Literal["tool_execution_update"] = "tool_execution_update"


@dataclass(frozen=True)
class ToolExecutionEndEvent:
    toolCallId: str
    toolName: str
    result: dict[str, Any]
    isError: bool
    type: Literal["tool_execution_end"] = "tool_execution_end"


@dataclass(frozen=True)
class QueueUpdateEvent:
    steering: list[str]
    followUp: list[str]
    type: Literal["queue_update"] = "queue_update"


@dataclass(frozen=True)
class CompactionStartEvent:
    reason: Literal["manual", "threshold", "overflow"]
    type: Literal["compaction_start"] = "compaction_start"


@dataclass(frozen=True)
class CompactionEndEvent:
    reason: str
    result: CompactionResult | None
    aborted: bool
    willRetry: bool
    errorMessage: str | None = None
    type: Literal["compaction_end"] = "compaction_end"


@dataclass(frozen=True)
class AutoRetryStartEvent:
    attempt: int
    maxAttempts: int
    delayMs: int
    errorMessage: str
    type: Literal["auto_retry_start"] = "auto_retry_start"


@dataclass(frozen=True)
class AutoRetryEndEvent:
    success: bool
    attempt: int
    finalError: str | None = None
    type: Literal["auto_retry_end"] = "auto_retry_end"


@dataclass(frozen=True)
class SummarizationRetryScheduledEvent:
    attempt: int
    maxAttempts: int
    delayMs: int
    errorMessage: str
    type: Literal["summarization_retry_scheduled"] = "summarization_retry_scheduled"


@dataclass(frozen=True)
class SummarizationRetryAttemptStartEvent:
    source: Literal["compaction", "branchSummary"]
    reason: str | None = None
    type: Literal["summarization_retry_attempt_start"] = "summarization_retry_attempt_start"


@dataclass(frozen=True)
class SummarizationRetryFinishedEvent:
    type: Literal["summarization_retry_finished"] = "summarization_retry_finished"


@dataclass(frozen=True)
class ExtensionErrorEvent:
    extensionPath: str
    event: str
    error: str
    type: Literal["extension_error"] = "extension_error"


@dataclass(frozen=True)
class RawEvent:
    """Fallback for an event `type` this SDK version doesn't know about yet."""

    raw: dict[str, Any]
    type: str = "unknown"


AgentSessionEvent = Union[
    AgentStartEvent,
    AgentEndEvent,
    AgentSettledEvent,
    TurnStartEvent,
    TurnEndEvent,
    MessageStartEvent,
    MessageUpdateEvent,
    MessageEndEvent,
    BashExecutionUpdateEvent,
    ToolExecutionStartEvent,
    ToolExecutionUpdateEvent,
    ToolExecutionEndEvent,
    QueueUpdateEvent,
    CompactionStartEvent,
    CompactionEndEvent,
    AutoRetryStartEvent,
    AutoRetryEndEvent,
    SummarizationRetryScheduledEvent,
    SummarizationRetryAttemptStartEvent,
    SummarizationRetryFinishedEvent,
    ExtensionErrorEvent,
    RawEvent,
]


def parse_event(raw: dict[str, Any]) -> AgentSessionEvent:
    kind = raw.get("type")

    if kind == "agent_start":
        return AgentStartEvent()
    if kind == "agent_end":
        return AgentEndEvent(
            messages=[parse_agent_message(m) for m in raw.get("messages", [])],
            willRetry=raw.get("willRetry", False),
        )
    if kind == "agent_settled":
        return AgentSettledEvent()
    if kind == "turn_start":
        return TurnStartEvent()
    if kind == "turn_end":
        return TurnEndEvent(
            message=parse_agent_message(raw["message"]),
            toolResults=[parse_agent_message(m) for m in raw.get("toolResults", [])],
        )
    if kind == "message_start":
        return MessageStartEvent(message=parse_agent_message(raw["message"]))
    if kind == "message_update":
        return MessageUpdateEvent(
            message=parse_agent_message(raw["message"]),
            assistantMessageEvent=parse_assistant_message_event(raw["assistantMessageEvent"]),
        )
    if kind == "message_end":
        return MessageEndEvent(message=parse_agent_message(raw["message"]))
    if kind == "bash_execution_update":
        return BashExecutionUpdateEvent(delta=raw.get("delta", ""), id=raw.get("id"))
    if kind == "tool_execution_start":
        return ToolExecutionStartEvent(
            toolCallId=raw["toolCallId"], toolName=raw["toolName"], args=raw.get("args", {})
        )
    if kind == "tool_execution_update":
        return ToolExecutionUpdateEvent(
            toolCallId=raw["toolCallId"],
            toolName=raw["toolName"],
            args=raw.get("args", {}),
            partialResult=raw.get("partialResult", {}),
        )
    if kind == "tool_execution_end":
        return ToolExecutionEndEvent(
            toolCallId=raw["toolCallId"],
            toolName=raw["toolName"],
            result=raw.get("result", {}),
            isError=raw.get("isError", False),
        )
    if kind == "queue_update":
        return QueueUpdateEvent(steering=raw.get("steering", []), followUp=raw.get("followUp", []))
    if kind == "compaction_start":
        return CompactionStartEvent(reason=raw.get("reason", "manual"))
    if kind == "compaction_end":
        return CompactionEndEvent(
            reason=raw.get("reason", ""),
            result=parse_compaction_result(raw.get("result")),
            aborted=raw.get("aborted", False),
            willRetry=raw.get("willRetry", False),
            errorMessage=raw.get("errorMessage"),
        )
    if kind == "auto_retry_start":
        return AutoRetryStartEvent(
            attempt=raw["attempt"],
            maxAttempts=raw["maxAttempts"],
            delayMs=raw["delayMs"],
            errorMessage=raw.get("errorMessage", ""),
        )
    if kind == "auto_retry_end":
        return AutoRetryEndEvent(
            success=raw.get("success", False), attempt=raw.get("attempt", 0), finalError=raw.get("finalError")
        )
    if kind == "summarization_retry_scheduled":
        return SummarizationRetryScheduledEvent(
            attempt=raw["attempt"],
            maxAttempts=raw["maxAttempts"],
            delayMs=raw["delayMs"],
            errorMessage=raw.get("errorMessage", ""),
        )
    if kind == "summarization_retry_attempt_start":
        return SummarizationRetryAttemptStartEvent(
            source=raw.get("source", "compaction"), reason=raw.get("reason")
        )
    if kind == "summarization_retry_finished":
        return SummarizationRetryFinishedEvent()
    if kind == "extension_error":
        return ExtensionErrorEvent(
            extensionPath=raw.get("extensionPath", ""),
            event=raw.get("event", ""),
            error=raw.get("error", ""),
        )
    return RawEvent(raw=raw, type=str(kind))
