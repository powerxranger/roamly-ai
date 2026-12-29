"""Semantic Router Agent: classifies travel queries and routes execution without keyword matching."""

from datetime import date

from langchain_core.messages import HumanMessage, SystemMessage

from src.agents.prompts import ROUTER_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ROUTER
from src.graph.state import TripState
from src.models.trip import Intent
from src.utils.llm_calls import count_llm_calls
from src.utils.place import is_place_like, normalize_place


def _format_conversation(
    messages: list,
    max_human_messages: int = 3,
    max_chars: int = 400,
) -> str:
    """Render recent user turns plus the latest answer, skipping internal notes.

    Planning nodes emit short progress notes ("Flights generated") between the
    user's question and the final answer. Taking only the latest assistant turn
    keeps the context substantive instead of spending the prompt budget on
    those notes.
    """
    human_indices = [
        index
        for index, message in enumerate(messages)
        if getattr(message, "type", "") == "human"
    ][-max_human_messages:]
    ai_indices = [
        index
        for index, message in enumerate(messages)
        if getattr(message, "type", "") == "ai"
    ]

    lines: list[str] = []
    for index in sorted(set(human_indices + ai_indices[-1:])):
        message = messages[index]
        role = getattr(message, "type", "")
        content = str(getattr(message, "content", "") or "").strip()
        if not content:
            continue
        if len(content) > max_chars:
            content = content[:max_chars].rstrip() + "…"
        lines.append(f"{'Traveler' if role == 'human' else 'Roamly'}: {content}")
    return "\n".join(lines) or "No prior conversation."


def _conversation_messages(messages: list, query: str) -> list:
    """Drop the trailing current query when present, keeping all prior turns."""
    if messages and str(getattr(messages[-1], "content", "")).strip() == query.strip():
        return messages[:-1]
    return messages


def _valid_place(value: str | None) -> str:
    if not is_place_like(value):
        return ""
    return normalize_place(value)


def _resolve_route_fields(
    intent_type: str,
    destination: str | None,
    origin: str | None,
    existing_destination: str,
    existing_origin: str,
) -> tuple[str, str]:
    """Keep routing state clean: never store a raw question as a destination."""
    established_destination = _valid_place(existing_destination)
    established_origin = _valid_place(existing_origin)
    if intent_type == "off_topic" or (
        intent_type == "question" and established_destination
    ):
        return established_destination, established_origin
    return (
        _valid_place(destination) or established_destination,
        _valid_place(origin) or established_origin,
    )


async def classify_intent(state: TripState) -> dict:
    query = state.get("query", "")
    existing_dest = _valid_place(state.get("destination"))
    existing_origin = _valid_place(state.get("origin"))
    existing_intent = state.get("intent") or {}
    existing_arrival = str(existing_intent.get("arrival_city") or "").strip()
    existing_return = str(existing_intent.get("return_city") or "").strip()
    existing_start = state.get("travel_start_date") or existing_intent.get("travel_start_date")
    existing_end = state.get("travel_end_date") or existing_intent.get("travel_end_date")
    has_flights = bool(state.get("flights"))
    has_hotels = bool(state.get("hotels"))
    has_itinerary = bool(state.get("itinerary_text"))

    conversation = _format_conversation(
        _conversation_messages(list(state.get("messages") or []), query)
    )

    prompt = ROUTER_PROMPT.format(
        existing_destination=existing_dest or "None (New Session)",
        existing_origin=existing_origin or "None",
        existing_arrival=existing_arrival or "None",
        existing_return=existing_return or "None",
        has_flights="Yes" if has_flights else "No",
        has_hotels="Yes" if has_hotels else "No",
        has_itinerary="Yes" if has_itinerary else "No",
        conversation_context=conversation,
        today=date.today().isoformat(),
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
    existing_style = str(existing_intent.get("stay_style") or "unspecified")
    if intent.stay_style == "unspecified" and existing_style != "unspecified":
        intent_dict["stay_style"] = existing_style
    existing_count = existing_intent.get("traveler_count")
    if intent.traveler_count is None and existing_count:
        intent_dict["traveler_count"] = existing_count
    existing_budget = existing_intent.get("budget_amount")
    if intent.budget_amount is None and existing_budget is not None:
        intent_dict["budget_amount"] = existing_budget
    existing_scope = str(existing_intent.get("budget_scope") or "unspecified")
    if intent_dict.get("budget_scope") == "unspecified" and existing_scope != "unspecified":
        intent_dict["budget_scope"] = existing_scope
    if intent.intent_type in ("change_hotels", "change_transit") and has_itinerary:
        # A new stay or transit mode changes the base/budget/day flow, so
        # re-run the itinerary too instead of keeping a stale schedule.
        intent_dict["needs_itinerary"] = True

    final_destination, final_origin = _resolve_route_fields(
        intent.intent_type,
        intent.destination,
        intent.origin,
        existing_dest,
        existing_origin,
    )
    same_destination = bool(existing_dest) and (
        final_destination.strip().lower() == existing_dest.strip().lower()
    )

    # Preserve trip context that the router omitted on this turn.
    existing_currency = str(existing_intent.get("currency_code") or "").strip()
    if not str(intent_dict.get("currency_code") or "").strip() and existing_currency:
        intent_dict["currency_code"] = existing_currency
    if same_destination:
        for field in ("arrival_city", "return_city", "primary_city"):
            if not str(intent_dict.get(field) or "").strip():
                previous = str(existing_intent.get(field) or "").strip()
                if previous:
                    intent_dict[field] = previous
    if (
        intent.duration_days is None
        and existing_intent.get("duration_days")
        and (same_destination or intent.intent_type != "new_trip")
    ):
        intent_dict["duration_days"] = existing_intent["duration_days"]

    existing_dates = state.get("travel_dates")
    supplied_new_timing = bool(
        intent.travel_dates or intent.travel_start_date or intent.travel_end_date
    )
    is_side_question = intent.intent_type == "question" and bool(existing_dest)
    keep_existing_context = (
        is_side_question or not existing_dest or same_destination or intent.intent_type != "new_trip"
    )
    base_dates = existing_dates if keep_existing_context else None
    final_travel_dates = intent.travel_dates or base_dates
    if is_side_question:
        final_travel_dates = existing_dates
        final_start_date = existing_start
        final_end_date = existing_end
    elif intent.travel_start_date or intent.travel_end_date:
        final_start_date = intent.travel_start_date
        final_end_date = intent.travel_end_date
    elif final_travel_dates == existing_dates:
        final_start_date = existing_start
        final_end_date = existing_end
    else:
        # Timing changed to a vague month/season: do not keep stale ISO dates.
        final_start_date = None
        final_end_date = None

    existing_precision = str(
        existing_intent.get("timeline_precision") or "unspecified"
    )
    if (
        not supplied_new_timing
        and keep_existing_context
        and existing_precision in {"exact", "month", "season"}
        and intent_dict.get("timeline_precision") == "unspecified"
    ):
        intent_dict["timeline_precision"] = existing_precision
    if not intent_dict.get("travel_dates") and final_travel_dates:
        intent_dict["travel_dates"] = final_travel_dates
    if not intent_dict.get("travel_start_date") and final_start_date:
        intent_dict["travel_start_date"] = final_start_date
    if not intent_dict.get("travel_end_date") and final_end_date:
        intent_dict["travel_end_date"] = final_end_date

    # Never let planning proceed without a duration or a departure point:
    # - the itinerary agent must use a traveler-chosen or derivable length,
    #   not a default 5/7-day guess;
    # - without an origin the transit research silently turns into a local
    #   trip with no flights.
    # The router prompt already asks the model to clarify both cases; enforce
    # them in code so a missed LLM instruction cannot ship a plan built on an
    # assumed starting city or trip length. Destination, origin, dates, and
    # duration stay in state so the next reply can go straight to planning.
    # Leave reply_message empty on this fallback path so quick_reply can write a
    # context-aware question instead of a canned template.
    missing_duration = not intent_dict.get("duration_days")
    missing_origin = not final_origin
    if intent.intent_type == "new_trip" and (missing_duration or missing_origin):
        updates = {
            "intent_type": "needs_details",
            "needs_flights": False,
            "needs_hotels": False,
            "needs_weather": False,
            "needs_itinerary": False,
            "reply_message": None,
        }
        if missing_duration:
            updates["duration_days"] = None
        if missing_origin:
            updates["origin"] = None
        intent_dict.update(updates)

    if intent.intent_type == "infeasible":
        # Never fan out to research agents for an impossible request.
        intent_dict.update(
            {
                "intent_type": "infeasible",
                "needs_flights": False,
                "needs_hotels": False,
                "needs_weather": False,
                "needs_itinerary": False,
            }
        )

    if intent.intent_type in ("off_topic", "needs_details", "infeasible"):
        # Single reply path: quick_reply writes the traveler-facing message from
        # the classified intent and extracted fields, never the router LLM.
        intent_dict["reply_message"] = None

    return {
        "intent": intent_dict,
        "destination": final_destination,
        "origin": final_origin,
        "travel_dates": final_travel_dates,
        "travel_start_date": final_start_date,
        "travel_end_date": final_end_date,
        "llm_calls": count_llm_calls(),
    }
