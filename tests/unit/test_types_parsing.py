"""Parsing tests using message/event shapes taken verbatim from docs/rpc.md."""

import unittest

from pi_agent_sdk.types import (
    AssistantMessage,
    BashExecutionMessage,
    MessageUpdateEvent,
    RawEvent,
    RawMessage,
    TextDeltaEvt,
    ToolResultMessage,
    UserMessage,
    parse_agent_message,
    parse_event,
)


class TestParseAgentMessage(unittest.TestCase):
    def test_user_message(self) -> None:
        raw = {"role": "user", "content": "Hello!", "timestamp": 1733234567890, "attachments": []}
        msg = parse_agent_message(raw)
        self.assertIsInstance(msg, UserMessage)
        self.assertEqual(msg.content, "Hello!")
        self.assertEqual(msg.timestamp, 1733234567890)

    def test_assistant_message(self) -> None:
        raw = {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Hello! How can I help?"},
                {"type": "thinking", "thinking": "User is greeting me..."},
                {"type": "toolCall", "id": "call_123", "name": "bash", "arguments": {"command": "ls"}},
            ],
            "api": "anthropic-messages",
            "provider": "anthropic",
            "model": "claude-sonnet-4-20250514",
            "usage": {
                "input": 100,
                "output": 50,
                "cacheRead": 0,
                "cacheWrite": 0,
                "cost": {
                    "input": 0.0003,
                    "output": 0.00075,
                    "cacheRead": 0,
                    "cacheWrite": 0,
                    "total": 0.00105,
                },
            },
            "stopReason": "stop",
            "timestamp": 1733234567890,
        }
        msg = parse_agent_message(raw)
        self.assertIsInstance(msg, AssistantMessage)
        self.assertEqual(len(msg.content), 3)
        self.assertEqual(msg.content[0].text, "Hello! How can I help?")
        self.assertEqual(msg.content[2].name, "bash")
        self.assertEqual(msg.stopReason, "stop")
        self.assertEqual(msg.usage.input, 100)
        self.assertAlmostEqual(msg.usage.cost.total, 0.00105)

    def test_tool_result_message(self) -> None:
        raw = {
            "role": "toolResult",
            "toolCallId": "call_123",
            "toolName": "bash",
            "content": [{"type": "text", "text": "total 48\ndrwxr-xr-x ..."}],
            "isError": False,
            "timestamp": 1733234567890,
        }
        msg = parse_agent_message(raw)
        self.assertIsInstance(msg, ToolResultMessage)
        self.assertEqual(msg.toolCallId, "call_123")
        self.assertFalse(msg.isError)

    def test_bash_execution_message(self) -> None:
        raw = {
            "role": "bashExecution",
            "command": "ls -la",
            "output": "total 48\ndrwxr-xr-x ...",
            "exitCode": 0,
            "cancelled": False,
            "truncated": False,
            "fullOutputPath": None,
            "timestamp": 1733234567890,
        }
        msg = parse_agent_message(raw)
        self.assertIsInstance(msg, BashExecutionMessage)
        self.assertEqual(msg.exitCode, 0)

    def test_unknown_role_falls_back_to_raw(self) -> None:
        raw = {"role": "somethingFromANewerPiVersion", "timestamp": 1}
        msg = parse_agent_message(raw)
        self.assertIsInstance(msg, RawMessage)
        self.assertEqual(msg.role, "somethingFromANewerPiVersion")


class TestParseEvent(unittest.TestCase):
    def test_message_update_text_delta(self) -> None:
        raw = {
            "type": "message_update",
            "message": {
                "role": "assistant",
                "content": [],
                "timestamp": 1,
                "stopReason": "stop",
            },
            "assistantMessageEvent": {
                "type": "text_delta",
                "contentIndex": 0,
                "delta": "Hello",
                "partial": {},
            },
        }
        event = parse_event(raw)
        self.assertIsInstance(event, MessageUpdateEvent)
        self.assertIsInstance(event.assistantMessageEvent, TextDeltaEvt)
        self.assertEqual(event.assistantMessageEvent.delta, "Hello")

    def test_agent_end(self) -> None:
        raw = {"type": "agent_end", "messages": [], "willRetry": False}
        event = parse_event(raw)
        self.assertEqual(event.willRetry, False)

    def test_queue_update(self) -> None:
        raw = {"type": "queue_update", "steering": ["Focus on error handling"], "followUp": []}
        event = parse_event(raw)
        self.assertEqual(event.steering, ["Focus on error handling"])

    def test_compaction_start(self) -> None:
        event = parse_event({"type": "compaction_start", "reason": "threshold"})
        self.assertEqual(event.reason, "threshold")

    def test_auto_retry_start(self) -> None:
        raw = {
            "type": "auto_retry_start",
            "attempt": 1,
            "maxAttempts": 3,
            "delayMs": 2000,
            "errorMessage": "529 overloaded",
        }
        event = parse_event(raw)
        self.assertEqual(event.attempt, 1)
        self.assertEqual(event.maxAttempts, 3)

    def test_unknown_event_type_falls_back_to_raw(self) -> None:
        raw = {"type": "some_future_event", "foo": "bar"}
        event = parse_event(raw)
        self.assertIsInstance(event, RawEvent)
        self.assertEqual(event.raw, raw)


if __name__ == "__main__":
    unittest.main()
