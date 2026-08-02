import json
import tempfile
import unittest
from pathlib import Path

from pi_agent_sdk.sessions.entries import SessionMessageEntry
from pi_agent_sdk.sessions.paths import encode_cwd_for_session_dir, session_dir_for_cwd
from pi_agent_sdk.sessions.reader import get_session_messages, list_sessions, read_session_file
from pi_agent_sdk.types import AssistantMessage, CompactionSummaryMessage, CustomMessage, UserMessage

FIXTURES = Path(__file__).parent.parent / "fixtures" / "sessions"


class TestReadSessionFile(unittest.TestCase):
    def test_linear_session_header_and_entries(self) -> None:
        parsed = read_session_file(FIXTURES / "linear_v3.jsonl")
        self.assertEqual(parsed.header.version, 3)
        self.assertEqual(parsed.header.cwd, "/path/to/project")
        self.assertEqual(len(parsed.entries), 4)
        self.assertEqual(parsed.leaf_id(), "d4e5f6g7")
        self.assertEqual(parsed.get_session_name(), "Refactor auth module")

    def test_message_entries_parsed_with_correct_roles(self) -> None:
        parsed = read_session_file(FIXTURES / "linear_v3.jsonl")
        message_entries = [e for e in parsed.entries if isinstance(e, SessionMessageEntry)]
        self.assertEqual(len(message_entries), 3)
        self.assertIsInstance(message_entries[0].message, UserMessage)
        self.assertIsInstance(message_entries[1].message, AssistantMessage)


class TestGetSessionMessages(unittest.TestCase):
    def test_follow_branch_false_returns_all_messages_in_file_order(self) -> None:
        messages = get_session_messages(FIXTURES / "linear_v3.jsonl", follow_branch=False)
        self.assertEqual(len(messages), 3)
        self.assertIsInstance(messages[0], UserMessage)

    def test_branching_session_only_follows_active_leaf(self) -> None:
        # with_compaction_and_branch.jsonl: a1 has two children (a2 and b1);
        # the file's last entry (b2) is on the b1 branch, so only a1's and
        # b2's messages should appear -- a2/a3/a4 (the other branch) must not.
        messages = get_session_messages(FIXTURES / "with_compaction_and_branch.jsonl")
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0].content, "first request")
        self.assertEqual(messages[1].content, "alternate branch prompt")

    def test_tree_has_two_children_at_the_fork(self) -> None:
        parsed = read_session_file(FIXTURES / "with_compaction_and_branch.jsonl")
        tree = parsed.get_tree()
        self.assertEqual(len(tree), 1)  # single root: a1
        root = tree[0]
        self.assertEqual(root.entry.id, "a1")
        self.assertEqual(len(root.children), 2)
        child_ids = {c.entry.id for c in root.children}
        self.assertEqual(child_ids, {"a2", "b1"})

    def test_compaction_on_active_branch_includes_summary_and_retained_tail(self) -> None:
        messages = get_session_messages(FIXTURES / "compaction_on_active_branch.jsonl")
        # [CompactionSummaryMessage, retainedTail(user, assistant), trailing "after compaction" user message]
        self.assertEqual(len(messages), 4)
        self.assertIsInstance(messages[0], CompactionSummaryMessage)
        self.assertEqual(messages[0].summary, "User discussed X, Y, Z...")
        self.assertIsInstance(messages[1], UserMessage)
        self.assertEqual(messages[1].content, "latest request")
        self.assertIsInstance(messages[2], AssistantMessage)
        self.assertIsInstance(messages[3], UserMessage)
        self.assertEqual(messages[3].content, "after compaction")


class TestV3HookMessageFixup(unittest.TestCase):
    def test_legacy_hook_message_role_becomes_custom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.jsonl"
            lines = [
                {"type": "session", "version": 2, "id": "x", "timestamp": "t", "cwd": "/y"},
                {
                    "type": "message",
                    "id": "m1",
                    "parentId": None,
                    "timestamp": "t2",
                    "message": {
                        "role": "hookMessage",
                        "customType": "audit",
                        "content": "logged",
                        "display": False,
                        "timestamp": 1,
                    },
                },
            ]
            path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")

            parsed = read_session_file(path)
            entry = parsed.entries[0]
            self.assertIsInstance(entry, SessionMessageEntry)
            self.assertIsInstance(entry.message, CustomMessage)
            self.assertEqual(entry.message.role, "custom")


class TestSessionDirPaths(unittest.TestCase):
    def test_encode_replaces_slashes(self) -> None:
        self.assertEqual(encode_cwd_for_session_dir("/home/user/project"), "-home-user-project")

    def test_session_dir_matches_documented_shape(self) -> None:
        # NOTE: cwd's leading "/" is itself replaced with "-" by the literal
        # documented rule, so an absolute path yields three leading dashes
        # (two from the `--...--` wrapper, one from the root slash), not
        # two. This looks surprising but matches `encode_cwd_for_session_dir`
        # applied literally -- flagging it here specifically so it isn't
        # "fixed" back to the more intuitive-looking two-dash form without
        # first checking a real Pi-created session directory.
        #
        # Use resolve() for the expected value too: on macOS firmlinks,
        # Path("/home/...").resolve() may rewrite under /System/Volumes/Data.
        cwd = "/home/user/project"
        encoded = encode_cwd_for_session_dir(str(Path(cwd).resolve()))
        directory = session_dir_for_cwd(cwd, agent_dir=Path("/agent"))
        self.assertEqual(directory, Path(f"/agent/sessions/--{encoded}--"))
        self.assertTrue(str(directory.name).startswith("---"))


class TestListSessions(unittest.TestCase):
    def test_list_sessions_reads_from_encoded_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            agent_dir = Path(tmp) / "agent"
            project_cwd = Path(tmp) / "myproject"
            project_cwd.mkdir()

            session_dir = session_dir_for_cwd(project_cwd, agent_dir=agent_dir)
            session_dir.mkdir(parents=True)
            (session_dir / "20241203_abcd.jsonl").write_bytes((FIXTURES / "linear_v3.jsonl").read_bytes())

            summaries = list_sessions(cwd=project_cwd, agent_dir=agent_dir)
            self.assertEqual(len(summaries), 1)
            self.assertEqual(summaries[0].name, "Refactor auth module")
            self.assertEqual(summaries[0].message_count, 3)

    def test_list_sessions_empty_when_no_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(list_sessions(cwd=Path(tmp) / "nothing-here", agent_dir=Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
