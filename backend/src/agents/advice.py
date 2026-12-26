"""Advice step: fast, context-grounded recommendations and travel Q&A without rerunning the pipeline."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import ADVICE_PROMPT, NO_DESTINATION_ADVICE_PROMPT
from src.clients.llm import get_llm, get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ADVICE
from src.graph.state import TripState
from src.mcp_servers.web_search import format_search_results, tavily_mcp_search
from src.models.trip import Advice, IMAGE_KINDS
from src.utils.llm_calls import count_llm_calls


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
            "llm_calls": count_llm_calls(),
        }

    origin = state.get("origin") or "Unspecified"
    itinerary_context = _format_itinerary_summary(state)

    # Targeted real-time web search for authentic local recommendations.
    search_context = ""
    try:
        search_query = f"{destination} {query} recommendations authentic top spots"
        search_results = await tavily_mcp_search(search_query)
        search_context = (
            format_search_results(search_results) if search_results else ""
        )
    except Exception as search_err:
        print(f"[Advice] Live web search unavailable ({search_err}). Falling back to local knowledge...")
        search_context = f"Local knowledge and recommendations for {destination} regarding: {query}."

    prompt = ADVICE_PROMPT.format(
        destination=destination,
        origin=origin,
        itinerary_context=itinerary_context,
        query=query,
        search_context=search_context,
    )

    try:
        structured_llm = get_structured_llm(
            Advice, max_tokens=LLM_MAX_TOKENS_ADVICE
        )
        response = await structured_llm.ainvoke([
            SystemMessage(content=f"You are an expert local guide and travel advisor for {destination}."),
            HumanMessage(content=prompt),
        ])
        if isinstance(response, Advice):
            answer = response.answer
            followup_suggestions = response.followup_suggestions or []
            image_query = response.image_query
            image_kind = response.image_kind
        elif isinstance(response, dict):
            answer = response.get("answer", "")
            followup_suggestions = response.get("followup_suggestions", [])
            image_query = response.get("image_query")
            image_kind = response.get("image_kind", "none")
        else:
            answer = getattr(response, "answer", str(response))
            followup_suggestions = getattr(response, "followup_suggestions", [])
            image_query = getattr(response, "image_query", None)
            image_kind = getattr(response, "image_kind", "none")
    except Exception as e:
        raise RuntimeError(f"Advice failed to answer '{query}': {e}") from e

    # Dict/attribute fallbacks bypass the Pydantic validators, so apply the
    # same contract here before the UI ever sees these fields.
    image_kind = str(image_kind or "none").strip().lower()
    if image_kind not in IMAGE_KINDS:
        image_kind = "none"
    image_query = str(image_query).strip() if image_query else None
    if image_kind == "none":
        image_query = None

    return {
        "messages": [AIMessage(content=answer)],
        "response_type": "conversation",
        "followup_suggestions": followup_suggestions,
        "image_query": image_query,
        "image_kind": image_kind,
        "llm_calls": count_llm_calls(),
    }
