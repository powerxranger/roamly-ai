"""Advice step: fast, context-grounded recommendations and travel Q&A without rerunning the pipeline."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import (
    ADVICE_PROMPT,
    IMAGE_INTENT_RULES,
    NO_DESTINATION_ADVICE_PROMPT,
)
from src.clients.llm import get_llm, get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ADVICE
from src.graph.state import TripState
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import Advice
from src.utils.llm_calls import count_llm_calls
from src.utils.place import is_place_like, normalize_place
from src.utils.provenance import LIVE_SEARCH, MODEL_KNOWLEDGE
from src.utils.redaction import redact_secrets


def _format_itinerary_summary(state: TripState) -> str:
    """Extract a full summary of active days to ground local recommendations."""
    itinerary_days = state.get("itinerary_days")
    if itinerary_days and isinstance(itinerary_days, list):
        lines = []
        for day in itinerary_days:
            day_num = day.get("day_number", "")
            title = day.get("title", "")
            morning = day.get("morning", "")
            afternoon = day.get("afternoon", "")
            evening = day.get("evening", "")
            details = [d for d in [morning, afternoon, evening] if d]
            summary_part = f" - {', '.join(details)}" if details else ""
            lines.append(f"- Day {day_num} ({title}){summary_part}")
        return "\n".join(lines)

    itinerary_text = state.get("itinerary_text", "")
    if itinerary_text and itinerary_text.strip():
        return itinerary_text.strip()

    return "No established itinerary yet."


async def answer_question(state: TripState) -> dict:
    query = state.get("query", "")
    intent = state.get("intent") or {}
    asked_destination = intent.get("destination")
    if is_place_like(asked_destination):
        destination = normalize_place(asked_destination)
    else:
        destination = (state.get("destination") or "").strip()

    # Without an established destination, searching the literal phrase
    # "the destination" returns a random city and the model treats it as the
    # trip context. Answer in plain text instead: general advice for generic
    # questions, or a clarification request when the question assumes a place.
    if not destination:
        try:
            prompt = NO_DESTINATION_ADVICE_PROMPT.format(query=query)
            llm = get_llm(max_tokens=LLM_MAX_TOKENS_ADVICE)
            response = await llm.ainvoke([
                SystemMessage(
                    content=(
                        "You are Roamly's travel assistant. No destination is set "
                        "yet; never guess or invent a city or country."
                    )
                ),
                HumanMessage(content=prompt),
            ])
            content = (
                response.content if hasattr(response, "content") else str(response)
            )
        except Exception as e:
            raise RuntimeError(f"Advice failed to answer '{query}': {e}") from e

        return {
            "messages": [AIMessage(content=content)],
            "response_type": "conversation",
            "followup_suggestions": [],
            "image_query": None,
            "image_kind": "none",
            "answer_source": MODEL_KNOWLEDGE,
            "llm_calls": count_llm_calls(),
        }

    origin = state.get("origin") or "Unspecified"
    itinerary_context = _format_itinerary_summary(state)

    # Targeted real-time web search for authentic local recommendations.
    search_context = ""
    advice_source = MODEL_KNOWLEDGE
    fallback_note = (
        f"No live web search results were available for {destination}. "
        "Answer from general travel knowledge and do not claim live verification."
    )
    try:
        search_query = f"{destination} {query} recommendations authentic top spots"
        search_results = await tavily_mcp_search(search_query)
        if search_results:
            search_context = str(search_results)
            advice_source = LIVE_SEARCH
        else:
            print("[Advice] Live web search returned no results. Falling back to local knowledge...")
            search_context = fallback_note
    except Exception as search_err:
        print(f"[Advice] Live web search unavailable ({redact_secrets(search_err)}). Falling back to local knowledge...")
        search_context = fallback_note

    prompt = ADVICE_PROMPT.format(
        destination=destination,
        origin=origin,
        itinerary_context=itinerary_context,
        query=query,
        search_context=search_context,
        image_rules=IMAGE_INTENT_RULES,
    )

    try:
        structured_llm = get_structured_llm(
            Advice, max_tokens=LLM_MAX_TOKENS_ADVICE
        )
        response: Advice = await structured_llm.ainvoke([
            SystemMessage(content=f"You are an expert local guide and travel advisor for {destination}."),
            HumanMessage(content=prompt),
        ])
    except Exception as e:
        raise RuntimeError(f"Advice failed to answer '{query}': {e}") from e

    # get_structured_llm returns a validated Advice model; its ImageIntent
    # validators already normalize image fields.
    return {
        "messages": [AIMessage(content=response.answer)],
        "response_type": "conversation",
        "followup_suggestions": response.followup_suggestions or [],
        "image_query": response.image_query,
        "image_kind": response.image_kind,
        "answer_source": advice_source,
        "llm_calls": count_llm_calls(),
    }
