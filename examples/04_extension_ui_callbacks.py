"""Answering an extension's interactive UI requests (select/confirm/input)
from Python, per docs/rpc.md's "Extension UI Protocol" section.

Requires an extension that actually calls `ctx.ui.select()`/`confirm()`/etc.
loaded via `PiSessionOptions.extensions=["./my-extension.ts"]` -- Pi's own
`examples/extensions/rpc-demo.ts` (in the pi-mono repo) is a ready-made one
to test against.
"""

import asyncio

from pi_agent_sdk import CallbackExtensionUIHandler, PiSession, PiSessionOptions


async def main() -> None:
    def on_confirm(title: str, message: str | None, timeout_ms: int | None) -> bool:
        print(f"[extension asks] {title}: {message}")
        return True  # always approve, for this example

    def on_select(title: str, options: list[str], timeout_ms: int | None) -> str:
        print(f"[extension asks] {title} -> choosing {options[0]!r}")
        return options[0]

    handler = CallbackExtensionUIHandler(confirm=on_confirm, select=on_select)
    options = PiSessionOptions(
        extensions=["./rpc-demo.ts"],  # path to an extension using ctx.ui.*
        extension_ui_handler=handler,
    )

    async with PiSession(options) as session:
        await session.prompt("/rpc-demo")  # invoke whatever command the extension registers
        async for _event in session.receive_response():
            pass


if __name__ == "__main__":
    asyncio.run(main())
