import unittest

from pi_agent_sdk._internal.jsonl import JsonlFrameBuffer, encode_line


class TestEncodeLine(unittest.TestCase):
    def test_appends_newline(self) -> None:
        self.assertEqual(
            encode_line({"type": "prompt", "message": "hi"}), b'{"type": "prompt", "message": "hi"}\n'
        )

    def test_preserves_unicode(self) -> None:
        out = encode_line({"message": "héllo"})
        self.assertIn("héllo", out.decode("utf-8"))


class TestJsonlFrameBuffer(unittest.TestCase):
    def test_single_complete_record(self) -> None:
        buf = JsonlFrameBuffer()
        records = buf.feed(b'{"type": "agent_start"}\n')
        self.assertEqual(records, [{"type": "agent_start"}])

    def test_partial_then_complete(self) -> None:
        buf = JsonlFrameBuffer()
        self.assertEqual(buf.feed(b'{"type": "age'), [])
        self.assertEqual(buf.feed(b'nt_start"}\n'), [{"type": "agent_start"}])

    def test_multiple_records_in_one_chunk(self) -> None:
        buf = JsonlFrameBuffer()
        records = buf.feed(b'{"a": 1}\n{"a": 2}\n{"a": 3}\n')
        self.assertEqual(records, [{"a": 1}, {"a": 2}, {"a": 3}])

    def test_strips_trailing_cr(self) -> None:
        buf = JsonlFrameBuffer()
        records = buf.feed(b'{"a": 1}\r\n')
        self.assertEqual(records, [{"a": 1}])

    def test_unicode_line_separator_inside_string_not_treated_as_newline(self) -> None:
        # U+2028 (LINE SEPARATOR) is valid inside a JSON string and must NOT
        # be treated as a record delimiter -- this is exactly the Node
        # `readline` bug docs/rpc.md calls out by name.
        buf = JsonlFrameBuffer()
        sep = "\u2028"
        payload = '{"a": "line' + sep + 'break"}'
        records = buf.feed(payload.encode("utf-8") + b"\n")
        self.assertEqual(records, [{"a": f"line{sep}break"}])

    def test_blank_lines_are_skipped(self) -> None:
        buf = JsonlFrameBuffer()
        records = buf.feed(b'\n{"a": 1}\n\n')
        self.assertEqual(records, [{"a": 1}])

    def test_feed_eof_flushes_trailing_record(self) -> None:
        buf = JsonlFrameBuffer()
        self.assertEqual(buf.feed(b'{"a": 1}'), [])  # no trailing \n yet
        self.assertEqual(buf.feed_eof(), [{"a": 1}])

    def test_feed_eof_on_empty_buffer_is_noop(self) -> None:
        buf = JsonlFrameBuffer()
        self.assertEqual(buf.feed_eof(), [])


if __name__ == "__main__":
    unittest.main()
