"""Finds hotel options for the destination through Tavily and emits structured Pydantic models."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import HOTEL_STRUCTURED_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_RESEARCH
from src.graph.state import TravelState
from src.mcp_servers.remote import tavily_mcp_search
from src.models.travel_models import HotelList, HotelOption
from src.utils.async_utils import bump_llm_calls


async def hotel_agent(state: TravelState):
    intent = state.get("intent") or {}
    existing_model = state.get("hotel_model")
    existing_hotels = state.get("hotel_results", "")

    # Skip scouting if semantic supervisor determined accommodations are not needed
    if not intent.get("needs_hotels", True):
        return {}

    destination = state.get("destination") or state.get("user_query", "")
    user_query = state.get("user_query", "")
    refinement = intent.get("refinement_summary", "")
    stay_preferences = refinement or user_query or "Balanced options across tiers"

    search_context = ""
    search_query = intent.get("hotel_search_query")
    if not search_query:
        search_query = f"hotels accommodations in {destination} {stay_preferences} rates"

    try:
        hotel_search_results = await tavily_mcp_search(search_query)
        search_context = str(hotel_search_results) if hotel_search_results else ""
    except Exception as search_err:
        print(f"[HotelAgent] Live web search unavailable ({search_err}). Falling back to model accommodation knowledge...")
        search_context = f"Top accommodations, luxury stays, and boutique hotels in {destination}."

    try:
        structured_llm = get_structured_llm(
            HotelList, max_tokens=LLM_MAX_TOKENS_RESEARCH
        )
        prompt = HOTEL_STRUCTURED_PROMPT.format(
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
        if existing_model:
            hotels = [HotelOption(**h) for h in existing_model]
        else:
            raise RuntimeError(f"HotelAgent failed to scout accommodations for '{destination}': {e}") from e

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
        "hotel_model": model_dicts,
        "hotel_results": formatted_text,
        "messages": [
            AIMessage(content="Hotel recommendations generated.")
        ],
        "llm_calls": bump_llm_calls(state),
    }
