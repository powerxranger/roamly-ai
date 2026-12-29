"""Quick reply step: answers off-topic and ambiguous messages with a short reply."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import QUICK_REPLY_PROMPT
from src.clients.llm import get_llm
from src.config.settings import LLM_MAX_TOKENS_QUICK_REPLY
from src.graph.state import TripState
from src.utils.llm_calls import count_llm_calls


def _router_context(state: TripState) -> str:
    """Render the router fields the quick-reply writer needs to tailor its reply."""
    intent = state.get("intent") or {}
    destination = state.get("destination") or intent.get("destination") or "Not set"
    origin = state.get("origin") or intent.get("origin") or "Not set"
    duration = intent.get("duration_days")
    travel_dates = state.get("travel_dates") or intent.get("travel_dates") or "Not set"
    style = intent.get("refinement_summary") or "None"
    return "\n".join(
        [
            f"Intent: {intent.get('intent_type') or 'unknown'}",
            f"Destination: {destination}",
            f"Departure origin: {origin}",
            f"Trip duration (days): {duration if duration else 'Not set'}",
            f"Travel dates: {travel_dates}",
            f"Trip style / preferences: {style}",
        ]
    )


async def quick_reply(state: TripState) -> dict:
    """Return a short conversational reply or a clarifying question."""
    intent = state.get("intent") or {}
    custom_msg = intent.get("reply_message")

    # Older router prompts or tests may supply an already-written reply.
    if custom_msg and custom_msg.strip():
        return {
            "messages": [AIMessage(content=custom_msg.strip())],
            "response_type": "conversation",
        }

    # Otherwise write the single reply from the router's structured context.
    query = state.get("query", "")
    context = _router_context(state)
    human_message = (
        "Router Context:\n"
        f"{context}\n\n"
        "Traveler's message:\n"
        f"{query}"
    )
    try:
        llm = get_llm(max_tokens=LLM_MAX_TOKENS_QUICK_REPLY)
        response = await llm.ainvoke([
            SystemMessage(content=QUICK_REPLY_PROMPT),
            HumanMessage(content=human_message),
        ])
        content = response.content if hasattr(response, "content") else str(response)
    except Exception as e:
        raise RuntimeError(f"QuickReply failed to process query '{query}': {e}") from e

    return {
        "messages": [AIMessage(content=content)],
        "response_type": "conversation",
        "llm_calls": count_llm_calls(),
    }
