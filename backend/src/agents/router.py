"""Semantic Router Agent: classifies travel queries and routes execution without keyword matching."""

from datetime import date, timedelta

from langchain_core.messages import HumanMessage, SystemMessage

from src.agents.prompts import ROUTER_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ROUTER
from src.graph.state import TripState
from src.models.trip import Intent
from src.utils.llm_calls import count_llm_calls
from src.utils.logistics import fold_place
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


def _same_place_name(left: str, right: str) -> bool:
    """Compare destination names after folding case, accents, and connectors."""
    if fold_place(left) == fold_place(right):
        return True

    def _core(value: str) -> str:
        head = str(value or "").split(",", 1)[0]
        tokens = [
            token
            for token in fold_place(head).split()
            if token not in {"and", "the"}
        ]
        return " ".join(tokens)

    return bool(left and right) and _core(left) == _core(right)


_ESTABLISHED_TRIP_INTENTS = frozenset(
    {"edit_itinerary", "change_hotels", "change_transit"}
)


def _resolve_route_fields(
    intent_type: str,
    destination: str | None,
    origin: str | None,
    existing_destination: str,
    existing_origin: str,
) -> tuple[str, str]:
    """Keep routing state clean and stable across turns.

    A place named while editing an established trip (a day trip, a hotel
    neighbourhood, a transit stop) is a delta to that trip, not a new main
    destination, so edits and side questions never move the destination.
    """
    established_destination = _valid_place(existing_destination)
    established_origin = _valid_place(existing_origin)
    if intent_type == "off_topic" or (
        intent_type == "question" and established_destination
    ):
        return established_destination, established_origin
    if intent_type in _ESTABLISHED_TRIP_INTENTS and established_destination:
        resolved_destination = established_destination
    else:
        resolved_destination = _valid_place(destination) or established_destination
    if (
        resolved_destination
        and established_destination
        and _same_place_name(resolved_destination, established_destination)
    ):
        # Keep the established spelling when the model rephrases the same place.
        resolved_destination = established_destination
    return resolved_destination, _valid_place(origin) or established_origin


def _itinerary_day_count(state: TripState) -> int | None:
    """Length of the established itinerary when one is already in state."""
    days = state.get("itinerary_days")
    if isinstance(days, list) and days:
        return len(days)
    plan = state.get("plan")
    if isinstance(plan, dict):
        plan_days = plan.get("itinerary_days")
        if isinstance(plan_days, list) and plan_days:
            return len(plan_days)
    return None


_COMPLETION_CONFIRM_PROMPT = """All required trip details are now known from earlier turns and the traveler's latest reply. Decide whether the completed trip is feasible to plan or infeasible as asked.

Completed Trip:
- Destination: {destination}
- Departure Origin: {origin}
- Duration (days): {duration}
- Travel dates: {travel_dates}
- Travelers: {travelers}
- Traveler's latest message: {query}

Rules:
- Return intent_type 'new_trip' when the trip can be planned as asked.
- Return intent_type 'infeasible' when it is physically impossible or clearly unrealistic as asked, for example a round trip whose long-haul travel consumes most of a short trip, or a required mode that cannot work.
- Never return 'needs_details': destination, origin, and duration are complete.

Return the Intent object and preserve the details already classified."""


async def _confirm_completed_trip(
    structured_llm,
    *,
    destination: str,
    origin: str,
    duration_days: int,
    travel_dates: str | None,
    traveler_count: int | None,
    query: str,
) -> str:
    """Resolve a completed clarification to 'new_trip' or 'infeasible'.

    The main router pass often labels a short reply like "3 days" as
    needs_details even when earlier turns already supplied origin and
    destination. Before promoting it to a plan, ask the same router model to
    judge feasibility with the complete merged trip in view.
    """
    prompt = _COMPLETION_CONFIRM_PROMPT.format(
        destination=destination,
        origin=origin,
        duration=duration_days,
        travel_dates=travel_dates or "unspecified",
        travelers=traveler_count or "unknown",
        query=query,
    )
    try:
        decision: Intent = await structured_llm.ainvoke(
            [
                SystemMessage(content="You are a precise JSON travel router."),
                HumanMessage(content=prompt),
            ]
        )
    except Exception as err:
        print(
            "[Router] Completion feasibility check failed "
            f"({type(err).__name__}); starting the plan."
        )
        return "new_trip"
    return "infeasible" if decision.intent_type == "infeasible" else "new_trip"


async def classify_intent(state: TripState) -> dict:
    query = state.get("query", "")
    existing_dest = _valid_place(state.get("destination"))
    existing_origin = _valid_place(state.get("origin"))
    existing_intent = state.get("intent") or {}
    existing_arrival = str(existing_intent.get("arrival_city") or "").strip()
    existing_return = str(existing_intent.get("return_city") or "").strip()
    existing_start = state.get("travel_start_date") or existing_intent.get("travel_start_date")
    existing_end = state.get("travel_end_date") or existing_intent.get("travel_end_date")
    has_flights = bool(state.get("flights") or state.get("flight_data"))
    has_hotels = bool(state.get("hotels") or state.get("hotel_data"))
    has_itinerary = bool(state.get("itinerary_text") or state.get("itinerary_days") or state.get("plan"))

    conversation = _format_conversation(
        _conversation_messages(list(state.get("messages") or []), query)
    )

    prompt = ROUTER_PROMPT.format(
        existing_destination=existing_dest or "None (New Session)",
        existing_origin=existing_origin or "None",
        existing_arrival=existing_arrival or "None",
        existing_return=existing_return or "None",
        existing_duration=existing_intent.get("duration_days") or "None",
        existing_dates=state.get("travel_dates") or existing_intent.get("travel_dates") or "None",
        existing_timing_precision=existing_intent.get("timeline_precision") or "unspecified",
        existing_budget=(
            f"{existing_intent.get('budget_amount')} "
            f"({existing_intent.get('budget_scope') or 'unspecified'})"
            if existing_intent.get("budget_amount") is not None
            else "None"
        ),
        existing_style=existing_intent.get("stay_style") or "unspecified",
        existing_travelers=existing_intent.get("traveler_count") or "unknown",
        existing_currency=existing_intent.get("currency_code") or "None",
        existing_one_way="Yes" if existing_intent.get("one_way") else "No",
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
    intent_type = intent.intent_type
    final_destination, final_origin = _resolve_route_fields(
        intent_type,
        intent.destination,
        intent.origin,
        existing_dest,
        existing_origin,
    )
    same_destination = (
        bool(existing_dest)
        and bool(final_destination)
        and _same_place_name(final_destination, existing_dest)
    )
    destination_changed = bool(
        existing_dest and final_destination and not same_destination
    )
    had_prior_trip = bool(
        existing_dest or has_itinerary or has_flights or has_hotels
    )
    # A destination switch resets trip context even when the model labels the
    # turn needs_details; same-destination follow-ups keep the prior context.
    keep_prior_trip = not destination_changed

    if keep_prior_trip:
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
        existing_currency = str(existing_intent.get("currency_code") or "").strip()
        if not str(intent_dict.get("currency_code") or "").strip() and existing_currency:
            intent_dict["currency_code"] = existing_currency
        if same_destination:
            for field in ("arrival_city", "return_city", "primary_city"):
                if not str(intent_dict.get(field) or "").strip():
                    previous = str(existing_intent.get(field) or "").strip()
                    if previous:
                        intent_dict[field] = previous

    existing_dates = state.get("travel_dates") or existing_intent.get(
        "travel_dates"
    )
    supplied_concrete_range = bool(
        intent.travel_start_date and intent.travel_end_date
    )
    supplied_new_timing = bool(
        intent.travel_dates or intent.travel_start_date or intent.travel_end_date
    )
    if (
        intent.duration_days is None
        and keep_prior_trip
        and not supplied_concrete_range
    ):
        inherited_duration = existing_intent.get("duration_days")
        if not inherited_duration:
            inherited_duration = _itinerary_day_count(state)
        if inherited_duration:
            intent_dict["duration_days"] = int(inherited_duration)

    is_side_question = intent_type == "question" and bool(existing_dest)
    keep_existing_context = (
        keep_prior_trip
        and (is_side_question or not existing_dest or same_destination or intent_type != "new_trip")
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

    if final_start_date and not final_end_date and intent_dict.get("duration_days"):
        try:
            start_day = date.fromisoformat(final_start_date)
            final_end_date = (
                start_day + timedelta(days=int(intent_dict["duration_days"]) - 1)
            ).isoformat()
        except (ValueError, TypeError):
            pass
    if final_start_date and final_end_date and not intent_dict.get("duration_days"):
        try:
            start_day = date.fromisoformat(final_start_date)
            end_day = date.fromisoformat(final_end_date)
            intent_dict["duration_days"] = max((end_day - start_day).days + 1, 1)
        except (ValueError, TypeError):
            pass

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

    # Deterministic completion rule: once a clarifying follow-up has supplied
    # every required field, do not ask again just because the model kept the
    # needs_details label on a short reply ("7 days"). Confirm with the router
    # whether the now-complete trip is plannable or infeasible first, so a very
    # short long-haul request becomes an infeasible reply instead of a plan.
    if (
        intent_type == "needs_details"
        and (existing_dest or existing_intent.get("intent_type") == "needs_details")
        and final_destination
        and final_origin
        and intent_dict.get("duration_days")
    ):
        completed_type = await _confirm_completed_trip(
            structured_llm,
            destination=final_destination,
            origin=final_origin,
            duration_days=int(intent_dict["duration_days"]),
            travel_dates=final_travel_dates,
            traveler_count=intent_dict.get("traveler_count"),
            query=query,
        )
        if completed_type == "infeasible":
            intent_type = "infeasible"
            intent_dict["intent_type"] = "infeasible"
        else:
            intent_type = "new_trip"
            intent_dict.update(
                intent_type="new_trip",
                needs_flights=True,
                needs_hotels=True,
                needs_weather=True,
                needs_itinerary=True,
            )

    # Deterministically enforce activation flags from the intent type so a
    # missed/omitted boolean cannot skip a required planning step.
    if intent_type in {"off_topic", "needs_details", "infeasible", "question"}:
        intent_dict.update(
            needs_flights=False,
            needs_hotels=False,
            needs_weather=False,
            needs_itinerary=False,
        )
    elif intent_type == "new_trip":
        if not any(
            intent_dict.get(flag)
            for flag in (
                "needs_flights",
                "needs_hotels",
                "needs_weather",
                "needs_itinerary",
            )
        ):
            intent_dict.update(
                needs_flights=True,
                needs_hotels=True,
                needs_weather=True,
                needs_itinerary=True,
            )
        intent_dict["needs_itinerary"] = True
    elif intent_type == "edit_itinerary":
        intent_dict.update(
            needs_flights=False,
            needs_hotels=False,
            needs_weather=False,
            needs_itinerary=True,
        )
    elif intent_type == "change_hotels":
        intent_dict.update(
            needs_flights=False,
            needs_hotels=True,
            needs_weather=False,
            needs_itinerary=True,
        )
    elif intent_type == "change_transit":
        intent_dict.update(
            needs_flights=True,
            needs_hotels=False,
            needs_weather=False,
            needs_itinerary=bool(has_itinerary),
        )

    # Timing or duration edits must refresh the components they invalidate.
    timing_changed = bool(
        keep_prior_trip
        and (
            final_travel_dates != existing_dates
            or final_start_date != existing_start
            or final_end_date != existing_end
        )
    )
    previous_duration = existing_intent.get("duration_days")
    new_duration = intent_dict.get("duration_days")
    duration_changed = bool(
        keep_prior_trip
        and previous_duration
        and new_duration
        and int(new_duration) != int(previous_duration)
    )
    if timing_changed and intent_dict.get("intent_type") not in {
        "question",
        "off_topic",
        "needs_details",
        "infeasible",
    }:
        intent_dict["needs_weather"] = True
    if duration_changed and intent_dict.get("intent_type") not in {
        "question",
        "off_topic",
        "needs_details",
        "infeasible",
    }:
        intent_dict["needs_weather"] = True
        if intent_dict.get("intent_type") != "new_trip":
            intent_dict["needs_hotels"] = True
            intent_dict["needs_itinerary"] = True

    # Never let planning proceed without a duration or a departure point:
    # - the itinerary agent must use a traveler-chosen or derivable length,
    #   not a default 5/7-day guess;
    # - without an origin the transit research silently turns into a local
    #   trip with no flights.
    missing_duration = not intent_dict.get("duration_days")
    missing_origin = not final_origin
    if intent_type == "new_trip" and (missing_duration or missing_origin):
        updates = {
            "intent_type": "needs_details",
            "needs_flights": False,
            "needs_hotels": False,
            "needs_weather": False,
            "needs_itinerary": False,
        }
        if missing_duration:
            updates["duration_days"] = None
        if missing_origin:
            updates["origin"] = None
        intent_dict.update(updates)

    if intent_type == "infeasible":
        intent_dict.update(
            {
                "intent_type": "infeasible",
                "needs_flights": False,
                "needs_hotels": False,
                "needs_weather": False,
                "needs_itinerary": False,
            }
        )

    result = {
        "intent": intent_dict,
        "destination": final_destination,
        "origin": final_origin,
        "travel_dates": final_travel_dates,
        "travel_start_date": final_start_date,
        "travel_end_date": final_end_date,
        "llm_calls": count_llm_calls(),
    }

    # A new-trip request with known details is a fresh plan for this thread:
    # clear the previous trip's research, itinerary, budget, and display state
    # so nothing from the old destination leaks into the new plan. A switch to
    # a different destination clears stale research even while details are
    # still missing or the new trip is ruled infeasible.
    resolved_type = intent_dict.get("intent_type")
    clears_prior_trip = had_prior_trip and (
        resolved_type == "new_trip"
        or (destination_changed and resolved_type in {"needs_details", "infeasible"})
    )
    if clears_prior_trip:
        result.update(
            {
                "flights": "",
                "hotels": "",
                "weather": "",
                "itinerary_text": "",
                "flight_data": None,
                "hotel_data": None,
                "weather_data": None,
                "itinerary_days": None,
                "plan": None,
                "summary": "",
                "estimated_budget": "",
                "recommendations": [],
                "followup_suggestions": [],
                "essentials": None,
                "image_query": None,
                "image_kind": "none",
                "answer_source": None,
            }
        )
    return result
