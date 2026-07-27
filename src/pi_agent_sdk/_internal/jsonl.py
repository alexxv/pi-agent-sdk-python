"""Strict JSONL framing helpers.

Per `docs/rpc.md`: "RPC mode uses strict JSONL semantics with LF (\\n) as the
only record delimiter... Do not use generic line readers that treat Unicode
separators as newlines." Node's `readline` is called out by name as
non-compliant because it also splits on U+2028/U+2029, which are valid
inside JSON strings.

Python's own `for line in text_stream` already only splits on the bytes it's
told to (and `asyncio.StreamReader.readline()` splits on b"\\n" only), so it's
safe by construction here -- but framing is implemented explicitly below
(byte-buffer + manual b"\\n" search) rather than relying on any line-based
stream API, so the invariant can't be silently broken later by swapping in a
different reader that reinterprets separators.
"""

from __future__ import annotations

import json
from typing import Any


def encode_line(obj: dict[str, Any]) -> bytes:
    """Serialize a command dict to a single JSONL record (with trailing \\n)."""
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


class JsonlFrameBuffer:
    """Accumulates raw bytes and yields complete JSON objects split on `\\n` only.

    Strips a trailing `\\r` per the docs' note about accepting `\\r\\n` input.
    """

    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, chunk: bytes) -> list[dict[str, Any]]:
        self._buffer += chunk
        records: list[dict[str, Any]] = []
        while True:
            newline_index = self._buffer.find(b"\n")
            if newline_index == -1:
                break
            line = self._buffer[:newline_index]
            self._buffer = self._buffer[newline_index + 1 :]
            if line.endswith(b"\r"):
                line = line[:-1]
            if not line.strip():
                continue
            records.append(json.loads(line.decode("utf-8")))
        return records

    def feed_eof(self) -> list[dict[str, Any]]:
        """Flush any trailing unterminated record on stream close."""
        if not self._buffer.strip():
            self._buffer = b""
            return []
        line = self._buffer
        if line.endswith(b"\r"):
            line = line[:-1]
        self._buffer = b""
        return [json.loads(line.decode("utf-8"))]
