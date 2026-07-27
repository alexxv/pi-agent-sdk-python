"""Read past sessions directly from disk -- no live `pi` process needed.

Mirrors claude_agent_sdk's list_sessions()/get_session_messages() helpers.
"""

from pi_agent_sdk import get_session_messages, list_sessions


def main() -> None:
    for summary in list_sessions():
        print(f"{summary.session_id}  {summary.name or '(untitled)'}  {summary.message_count} messages")

    sessions = list_sessions()
    if not sessions:
        print("no sessions found for the current directory")
        return

    messages = get_session_messages(sessions[0].path)
    for message in messages:
        print(type(message).__name__, getattr(message, "content", None))


if __name__ == "__main__":
    main()
