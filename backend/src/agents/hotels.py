"""Finds hotel options for the destination through Tavily and emits structured Pydantic models."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import HOTELS_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_RESEARCH
from src.graph.state import TripState
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import HotelList, Hotel
from src.utils.llm_calls import count_llm_calls


async def find_hotels(state: TripState):
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "new_trip")
    existing_model = state.get("hotel_data")
    existing_hotels = state.get("hotels", "")

    # Skip when the router decided accommodations are not needed
    if not intent.get("needs_hotels", True):
        return {}

    destination = state.get("destination") or state.get("query", "")
    query = state.get("query", "")
    refinement = intent.get("refinement_summary", "")
    stay_preferences = refinement or query or "Balanced options across tiers"

    search_context = ""
    search_query = intent.get("hotel_search_query")
    if not search_query:
        search_query = f"hotels accommodations in {destination} {stay_preferences} rates"

    try:
        hotel_search_results = await tavily_mcp_search(search_query)
        search_context = str(hotel_search_results) if hotel_search_results else ""
    except Exception as search_err:
        print(f"[Hotels] Live web search unavailable ({search_err}). Falling back to model accommodation knowledge...")
        search_context = f"Top accommodations, luxury stays, and boutique hotels in {destination}."

    try:
        structured_llm = get_structured_llm(
            HotelList, max_tokens=LLM_MAX_TOKENS_RESEARCH
        )
        prompt = HOTELS_PROMPT.format(
            destination=destination,
            stay_preferences=stay_preferences,
            hotel_data=search_context,
        )

        result: HotelList = await structured_llm.ainvoke([
            SystemMessage(content="You are an expert travel assistant. Emit structured hotel options with nightly rates in the relevant local currency or traveler's stated currency."),
            HumanMessage(content=prompt),
        ])

        hotels = result.hotels

    except Exception as e:
        if existing_model and intent_type != "new_trip":
            hotels = [Hotel(**h) for h in existing_model]
        else:
            raise RuntimeError(f"Hotels failed to research accommodations for '{destination}': {e}") from e

    model_dicts = [h.model_dump() for h in hotels]

    hotel_blocks = []
    for h in hotels:
        h_lines = [f"### {h.tier}: **{h.name}**"]
        if h.price_range:
            h_lines.append(f"- Nightly Rate: {h.price_range}")
        if h.location:
            h_lines.append(f"- Location: {h.location}")
        if h.amenities:
            h_lines.append(f"- Amenities: {', '.join(h.amenities)}")
        if h.description:
            h_lines.append(f"- Overview: {h.description}")
        hotel_blocks.append("\n".join(h_lines))
    formatted_text = "\n\n".join(hotel_blocks)

    return {
        "hotel_data": model_dicts,
        "hotels": formatted_text,
        "messages": [
            AIMessage(content="Hotel recommendations generated.")
        ],
        "llm_calls": count_llm_calls(),
    }
