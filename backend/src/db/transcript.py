"""Build a user-visible chat transcript from LangGraph state messages.

Older trips were saved before transcripts existed. Their graph state still
holds the full conversation, but it also contains short internal status
messages emitted by the research scouts. This module keeps the real turns and
drops the noise so a history row can be reconstructed faithfully.
"""

from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import HumanMessage

_INTERNAL_ASSISTANT_PREFIXES = (
    "Flight recommendations generated",
    "Hotel recommendations generated",
    "Weather intelligence fetched",
    "Preserved existing weather data",
)


def _content(message: Any) -> str:
    content = getattr(message, "content", message)
    return content if isinstance(content, str) else str(content)


def build_transcript(
    messages: list[Any],
    plan: dict[str, Any] | None,
    answer: str | None,
) -> list[dict[str, Any]]:
    """Return role/content turns, filtering internal agent status messages."""
    now = datetime.now(timezone.utc).isoformat()
    turns: list[dict[str, Any]] = []

    for message in messages:
        content = _content(message).strip()
        if not content:
            continue

        is_user = isinstance(message, HumanMessage)

        if not is_user and content.startswith(_INTERNAL_ASSISTANT_PREFIXES):
            continue

        turn: dict[str, Any] = {
            "role": "user" if is_user else "assistant",
            "content": content,
            "ts": now,
        }

        if not is_user:
            turn["response_type"] = "conversation"

        turns.append(turn)

    # Attach the latest plan to the assistant turn whose text matches the
    # stored plan answer, falling back to the last assistant turn.
    if plan:
        target = None

        for turn in turns:
            if turn["role"] != "assistant" or not answer:
                continue
            if (
                turn["content"] == answer
                or answer in turn["content"]
                or turn["content"] in answer
            ):
                target = turn

        if target is None:
            assistants = [turn for turn in turns if turn["role"] == "assistant"]
            target = assistants[-1] if assistants else None

        if target is not None:
            target["response_type"] = "plan"
            target["plan"] = plan
            target["llm_calls"] = 0

    return turns
