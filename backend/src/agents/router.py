"""Semantic Router Agent: classifies travel queries and routes execution without keyword matching."""

from langchain_core.messages import HumanMessage, SystemMessage

from src.agents.prompts import ROUTER_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ROUTER
from src.graph.state import TripState
from src.models.trip import Intent
from src.utils.llm_calls import count_llm_calls


async def classify_intent(state: TripState) -> dict:
    query = state.get("query", "")
    existing_dest = state.get("destination", "")
    existing_origin = state.get("origin", "")
    has_flights = bool(state.get("flights"))
    has_hotels = bool(state.get("hotels"))
    has_itinerary = bool(state.get("itinerary_text"))

    prompt = ROUTER_PROMPT.format(
        existing_destination=existing_dest or "None (New Session)",
        existing_origin=existing_origin or "None",
        has_flights="Yes" if has_flights else "No",
        has_hotels="Yes" if has_hotels else "No",
        has_itinerary="Yes" if has_itinerary else "No",
        query=query,
    )

    try:
        # Structured output backed by Pydantic with native json_schema
        structured_llm = get_structured_llm(
            Intent, max_tokens=LLM_MAX_TOKENS_ROUTER
        )
        intent: Intent = await structured_llm.ainvoke([
            SystemMessage(content="You are a precise JSON travel router."),
            HumanMessage(content=prompt),
        ])
    except Exception as e:
        raise RuntimeError(f"Router failed to classify travel intent: {e}") from e

    intent_dict = intent.model_dump()
    existing_dates = state.get("travel_dates")
    final_travel_dates = intent.travel_dates or existing_dates
    if intent.intent_type == "off_topic":
        final_destination = existing_dest
        final_origin = existing_origin
    elif intent.intent_type == "needs_details":
        final_destination = intent.destination or existing_dest
        final_origin = intent.origin or existing_origin
    else:
        final_destination = intent.destination or existing_dest or query.strip()
        final_origin = intent.origin or existing_origin

    return {
        "intent": intent_dict,
        "destination": final_destination,
        "origin": final_origin,
        "travel_dates": final_travel_dates,
        "llm_calls": count_llm_calls(),
    }
