"""Default `Transport`: spawns `pi --mode rpc ...` as a subprocess and speaks
strict newline-delimited JSON over its stdin/stdout, per `docs/rpc.md`.
"""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import AsyncIterator, Callable
from typing import Any

from pi_agent_sdk._internal.jsonl import JsonlFrameBuffer, encode_line
from pi_agent_sdk.errors import PiConnectionError, PiProcessExitedError
from pi_agent_sdk.transport import Transport

_STDERR_TAIL_LIMIT = 8192


class SubprocessCliTransport(Transport):
    """Spawns `[executable, *args]` and frames stdin/stdout as JSONL.

    `executable`/`args_prefix` are configurable rather than hardcoded to a
    bare `"pi"` on PATH, so callers can run Pi via `npx`, inside a container
    (`executable="docker", args_prefix=["run", "--rm", "-i", "my-image", "pi"]`),
    or from an explicit local build (`dist/cli.js`) without this class needing
    to change.
    """

    def __init__(
        self,
        executable: str,
        args_prefix: list[str],
        rpc_args: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        stderr_callback: Callable[[str], None] | None = None,
    ) -> None:
        self._executable = executable
        self._args_prefix = args_prefix
        self._rpc_args = rpc_args
        self._cwd = cwd
        self._env = env
        self._stderr_callback = stderr_callback

        self._process: asyncio.subprocess.Process | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._stderr_tail = bytearray()
        self._closed = False

    async def connect(self) -> None:
        if self._executable != self._executable.strip():
            raise PiConnectionError("executable path must not have leading/trailing whitespace")
        resolved = shutil.which(self._executable) if "/" not in self._executable else self._executable
        if resolved is None:
            raise PiConnectionError(
                f"could not find {self._executable!r} on PATH; set PiSessionOptions.executable "
                "to an explicit path, or install the `pi` CLI "
                "(npm install -g @earendil-works/pi-coding-agent)"
            )

        argv = [self._executable, *self._args_prefix, *self._rpc_args]
        try:
            self._process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._cwd,
                env=self._env,
            )
        except OSError as exc:
            raise PiConnectionError(f"failed to spawn {argv!r}: {exc}") from exc

        self._stderr_task = asyncio.create_task(self._drain_stderr())

    async def _drain_stderr(self) -> None:
        assert self._process is not None and self._process.stderr is not None
        while True:
            chunk = await self._process.stderr.read(4096)
            if not chunk:
                break
            self._stderr_tail = (self._stderr_tail + chunk)[-_STDERR_TAIL_LIMIT:]
            if self._stderr_callback is not None:
                self._stderr_callback(chunk.decode("utf-8", errors="replace"))

    async def write(self, data: dict[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            raise PiConnectionError("transport is not connected")
        if self._process.stdin.is_closing():
            raise PiConnectionError("stdin is closed; cannot write")
        self._process.stdin.write(encode_line(data))
        await self._process.stdin.drain()

    async def read_messages(self) -> AsyncIterator[dict[str, Any]]:
        if self._process is None or self._process.stdout is None:
            raise PiConnectionError("transport is not connected")
        buffer = JsonlFrameBuffer()
        stdout = self._process.stdout
        while True:
            chunk = await stdout.read(65536)
            if not chunk:
                for record in buffer.feed_eof():
                    yield record
                break
            for record in buffer.feed(chunk):
                yield record

        returncode = await self._process.wait()
        if returncode != 0 and not self._closed:
            raise PiProcessExitedError(returncode, self._stderr_tail.decode("utf-8", errors="replace"))

    async def close(self) -> None:
        self._closed = True
        if self._process is None:
            return
        if self._process.stdin is not None and not self._process.stdin.is_closing():
            self._process.stdin.close()
        if self._process.returncode is None:
            self._process.terminate()
            try:
                await asyncio.wait_for(self._process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self._process.kill()
                await self._process.wait()
        if self._stderr_task is not None:
            self._stderr_task.cancel()

    def is_ready(self) -> bool:
        return (
            self._process is not None
            and self._process.returncode is None
            and self._process.stdin is not None
            and not self._process.stdin.is_closing()
        )

    async def end_input(self) -> None:
        if self._process is not None and self._process.stdin is not None:
            if self._process.stdin.can_write_eof():
                self._process.stdin.write_eof()
