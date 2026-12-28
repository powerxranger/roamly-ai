"""Combines flights, hotels, weather, essentials, and live web consensus into a structured itinerary and trip summary."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import ITINERARY_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import (
    LLM_MAX_TOKENS_PLAN,
    LLM_REQUEST_TIMEOUT_PLAN,
    LLM_THINKING_PLAN,
)
from src.graph.state import TripState
from src.models.trip import Itinerary, ItineraryDay
from src.utils.budget import format_budget
from src.utils.currency import (
    currency_rule,
    normalize_budget_currency,
    resolve_currency,
)
from src.utils.llm_calls import count_llm_calls
from src.utils.logistics import route_constraint
from src.utils.place import is_place_like, normalize_place
from src.utils.plan_builder import build_trip_plan


def _overnight_bases_text(hotel_data) -> str:
    """Authoritative overnight bases derived from multi-city hotel stays."""
    stays = [
        hotel
        for hotel in (hotel_data or [])
        if isinstance(hotel, dict) and hotel.get("nights")
    ]
    if len(stays) < 2:
        return ""
    parts: list[str] = []
    total = 0
    for hotel in stays:
        nights = int(hotel.get("nights") or 0)
        base = str(
            hotel.get("city") or hotel.get("location") or hotel.get("name") or ""
        ).strip()
        if not base or nights <= 0:
            continue
        unit = "night" if nights == 1 else "nights"
        parts.append(f"{base} ({nights} {unit})")
        total += nights
    if not parts:
        return ""
    return (
        f"{' -> '.join(parts)}; total {total} nights. Use exactly these overnight "
        "bases and night counts in this order; do not add or remove overnight bases."
    )


def _resolve_plan_destination(*candidates: str | None) -> str:
    """First structurally valid place wins, with the itinerary's answer first."""
    for candidate in candidates:
        if is_place_like(candidate):
            return normalize_place(candidate)
    return ""


def _existing_itinerary_context(
    existing_model,
    existing_plan,
    history,
    *,
    max_chars: int = 3200,
) -> str:
    """Compact view of the prior itinerary and original requests for edit turns."""
    lines: list[str] = []
    requests = [str(item).strip() for item in (history or []) if str(item).strip()]
    if requests:
        lines.append("Traveler requests so far: " + " | ".join(requests[-3:]))
    if isinstance(existing_plan, dict) and existing_plan.get("overview_summary"):
        lines.append(f"Existing overview: {existing_plan.get('overview_summary')}")
    for day in existing_model or []:
        if not isinstance(day, dict):
            continue
        title = str(day.get("title") or "").strip()
        parts = [
            str(day.get(key) or "").strip()[:240]
            for key in ("morning", "afternoon", "evening")
            if str(day.get(key) or "").strip()
        ]
        detail = " | ".join(parts)
        lines.append(
            f"Day {day.get('day_number', '?')}: {title}"
            + (f" — {detail}" if detail else "")
        )
    text = "\n".join(lines)
    return text[:max_chars].rstrip() + ("…" if len(text) > max_chars else "")


async def plan_itinerary(state: TripState):
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "new_trip")
    routing_destination = state.get("destination") or ""
    flight_destination = (state.get("flight_data") or {}).get("destination") or ""
    prompt_destination = _resolve_plan_destination(
        routing_destination,
        flight_destination,
        state.get("query"),
    )
    origin = state.get("origin") or intent.get("origin") or ""
    existing_model = state.get("itinerary_days")
    existing_plan = state.get("plan")
    needs_itinerary = intent.get("needs_itinerary", True)
    generated_destination = ""
    essentials = None
    image_query = None
    image_kind = "none"

    # If the router decided the itinerary is not needed:
    if not needs_itinerary:
        # If no established plan or component updates exist, skip execution cleanly
        if not (existing_model or existing_plan or state.get("flight_data") or state.get("hotel_data") or state.get("weather_data")):
            return {}

        # Preserve established itinerary schedule when modifying specific trip components
        days = [ItineraryDay(**d) for d in existing_model] if existing_model else []
        rationale = "Retained established itinerary schedule."
        summary = state.get("summary", "")
        if not summary and existing_plan:
            summary = existing_plan.get("overview_summary", "")
        estimated_budget = state.get("estimated_budget") or (existing_plan.get("estimated_budget") if existing_plan else None)
        recommendations = state.get("recommendations") or (existing_plan.get("recommendations", []) if existing_plan else [])
        followup_suggestions = state.get("followup_suggestions") or (existing_plan.get("followup_suggestions", []) if existing_plan else [])
        essentials = state.get("essentials_data") or state.get("essentials") or (existing_plan.get("essentials") if existing_plan else None)
        llm_increment = 0
    else:
        requested_duration = intent.get("duration_days")

        duration_context = ""
        if requested_duration:
            duration_label = f"{requested_duration} Days (User Requested)"
            duration_context = (
                f"Use exactly {requested_duration} days. Generate Day 1 through "
                f"Day {requested_duration}; do not add or remove days."
            )
        elif existing_model:
            duration_label = f"{len(existing_model)} Days (Preserved from prior session)"
            duration_context = f"Maintaining the established {len(existing_model)}-day schedule."
        else:
            raise RuntimeError(
                f"Itinerary requires a trip duration for '{prompt_destination}'. "
                "Ask the user how many days they want before planning."
            )

        refinement_context = ""
        if existing_model and intent.get("refinement_summary"):
            refinement_context = (
                f"The user requested this specific refinement: "
                f"'{intent.get('refinement_summary')}'. Incorporate this while preserving "
                "unaffected days and the traveler's original stated interests from the "
                "Existing Itinerary."
            )
        elif intent.get("refinement_summary"):
            refinement_context = f"Traveler style, companions, and preferences: '{intent.get('refinement_summary')}'. Tailor daily pace, activities, and dining accordingly."

        if existing_model or existing_plan:
            existing_context = _existing_itinerary_context(
                existing_model, existing_plan, state.get("history")
            )
        else:
            existing_context = "No prior itinerary (new trip)."

        currency = resolve_currency(
            intent.get("currency_code"), query=state.get("query", "")
        )
        flight_data = state.get("flight_data") or {}
        route_text = route_constraint(
            prompt_destination or state.get("destination", ""),
            arrival_city=intent.get("arrival_city"),
            return_city=(intent.get("return_city") or flight_data.get("return_city")),
        )
        hotels_text = state.get("hotels", "") or "Standard accommodations."
        overnight_bases = _overnight_bases_text(state.get("hotel_data"))
        if overnight_bases:
            hotels_text = (
                f"{hotels_text}\n\nAuthoritative Overnight Bases: {overnight_bases}"
            )

        try:
            structured_llm = get_structured_llm(
                Itinerary,
                max_tokens=LLM_MAX_TOKENS_PLAN,
                timeout=LLM_REQUEST_TIMEOUT_PLAN,
                thinking=LLM_THINKING_PLAN,
            )
            prompt = ITINERARY_PROMPT.format(
                destination=prompt_destination,
                query=state.get("query", "") or "Initial plan request.",
                origin=state.get("origin", "") or "Local or unspecified origin",
                requested_duration=duration_label,
                duration_context=duration_context,
                flights=state.get("flights", "") or "Direct regional transit.",
                hotels=hotels_text,
                weather=state.get("weather", "") or "Seasonal climate.",
                currency_rule=currency_rule(currency),
                route_constraint=route_text,
                existing_context=existing_context,
                refinement_context=refinement_context or "Initial planning.",
            )

            result: Itinerary = await structured_llm.ainvoke([
                SystemMessage(content="You are an expert travel planner. Determine recommended trip length, architect structured day plans, and synthesize a clear trip overview and budget."),
                HumanMessage(content=prompt),
            ])

            days = result.days
            rationale = result.duration_rationale
            summary = result.summary
            structured_budget = format_budget(
                [item.model_dump() for item in (result.budget_items or [])],
                basis=result.budget_basis,
                currency=currency,
                hotel_data=state.get("hotel_data"),
                total_nights=max(len(days) - 1, 0),
            )
            estimated_budget = structured_budget or normalize_budget_currency(
                result.estimated_budget, currency_hint=currency
            )
            recommendations = result.recommendations
            followup_suggestions = result.followup_suggestions
            essentials = state.get("essentials_data")
            if not essentials and intent_type != "new_trip" and existing_plan:
                essentials = existing_plan.get("essentials")
            generated_destination = result.destination or ""
            image_query = result.image_query
            image_kind = result.image_kind
            llm_increment = 1

        except Exception as e:
            if existing_model and intent_type != "new_trip":
                days = [ItineraryDay(**d) for d in existing_model]
                rationale = "Retained established itinerary schedule."
                summary = state.get("summary", "")
                estimated_budget = state.get("estimated_budget")
                recommendations = state.get("recommendations", [])
                followup_suggestions = state.get("followup_suggestions", [])
                essentials = state.get("essentials_data")
                if not essentials and intent_type != "new_trip" and existing_plan:
                    essentials = existing_plan.get("essentials")
                llm_increment = 0
            else:
                raise RuntimeError(f"Itinerary failed to generate itinerary for '{prompt_destination}': {e}") from e

    destination = _resolve_plan_destination(
        generated_destination,
        routing_destination,
        flight_destination,
    )

    model_dicts = [d.model_dump() for d in days]

    header_text = f"**Duration**: {len(days)} Days"
    if rationale:
        header_text += f" - *{rationale}*\n\n"
    else:
        header_text += "\n\n"

    day_blocks = []
    for d in days:
        d_lines = [f"### Day {d.day_number}: {d.title}"]
        if d.morning:
            d_lines.append(f"- Morning: {d.morning}")
        if d.afternoon:
            d_lines.append(f"- Afternoon: {d.afternoon}")
        if d.evening:
            d_lines.append(f"- Evening: {d.evening}")
        if d.highlights:
            d_lines.extend(f"- Highlight: {h}" for h in d.highlights)
        day_blocks.append("\n".join(d_lines))

    formatted_itinerary = header_text + "\n\n".join(day_blocks)

    # Assemble the clean typed TripPlan model directly (Zero regex)
    structured_plan = build_trip_plan(
        destination=destination,
        origin=origin or None,
        travel_dates=state.get("travel_dates") or intent.get("travel_dates"),
        overview_summary=summary,
        estimated_budget=estimated_budget,
        recommendations=recommendations,
        flight_data=state.get("flight_data"),
        hotel_data=state.get("hotel_data"),
        itinerary_data=model_dicts,
        weather_data=state.get("weather_data"),
        duration_days=intent.get("duration_days") or (len(days) if days else None),
        followup_suggestions=followup_suggestions,
        essentials=essentials,
    )

    budget_line = f"- Total Estimated Budget: {estimated_budget}\n\n" if estimated_budget else ""
    recs_section = (
        f"## Travel Tips\n" + "\n".join(f"- {rec}" for rec in recommendations) + "\n\n"
        if recommendations
        else ""
    )
    refinements_section = (
        f"## Suggested Follow-ups\n" + "\n".join(f"- {p}" for p in followup_suggestions)
        if followup_suggestions
        else ""
    )

    formatted_answer = (
        f"## Trip Summary\n"
        f"{summary}\n\n"
        f"{budget_line}"
        f"{recs_section}"
        f"{refinements_section}"
    ).strip()

    return {
        "destination": destination,
        "itinerary_days": model_dicts,
        "itinerary_text": formatted_itinerary,
        "summary": summary,
        "estimated_budget": estimated_budget,
        "recommendations": recommendations,
        "followup_suggestions": followup_suggestions,
        "image_query": image_query,
        "image_kind": image_kind,
        "essentials": structured_plan.get("essentials"),
        "plan": structured_plan,
        "response_type": "plan",
        "messages": [AIMessage(content=formatted_answer)],
        "llm_calls": count_llm_calls(llm_increment),
    }
