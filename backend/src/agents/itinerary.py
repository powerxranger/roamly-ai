"""Combines flights, hotels, weather, and live web consensus into a structured itinerary and trip summary."""

import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import ITINERARY_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import (
    LLM_MAX_TOKENS_PLAN,
    LLM_REQUEST_TIMEOUT_PLAN,
    LLM_THINKING_PLAN,
)
from src.graph.state import TripState
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import Essentials, Itinerary, ItineraryDay
from src.utils.llm_calls import count_llm_calls
from src.utils.place import is_place_like, normalize_place
from src.utils.plan_builder import build_trip_plan


def _resolve_plan_destination(*candidates: str | None) -> str:
    """First structurally valid place wins, with the itinerary's answer first."""
    for candidate in candidates:
        if is_place_like(candidate):
            return normalize_place(candidate)
    return ""


def _essentials_dict(essentials: Essentials | dict | None) -> dict | None:
    """Return a serializable essentials block, or None when there is nothing to show."""
    if not essentials:
        return None
    raw = essentials.model_dump() if isinstance(essentials, Essentials) else essentials
    model = Essentials.model_validate(raw)
    has_content = bool(
        model.phrases
        or model.etiquette
        or model.souvenirs
        or model.cash.currency
        or model.cash.daily_range
        or model.cash.card_acceptance
        or model.cash.notes
        or model.emergency
        or model.emergency_note
    )
    return model.model_dump() if has_content else None


async def _emergency_search_context(destination: str) -> str:
    """Fetch live emergency-contact context so the model never invents numbers."""
    try:
        results = await tavily_mcp_search(
            f"official emergency phone numbers {destination} police ambulance fire embassy"
        )
        return str(results) if results else ""
    except Exception as search_err:
        print(f"[Itinerary] Emergency contact search unavailable ({search_err}).")
        return ""


def _ground_emergency_contacts(contacts, context: str) -> list:
    """Keep only contacts whose number appears in the live search context."""
    if not contacts:
        return []
    haystack = re.sub(r"[^\d]", "", context or "")
    if not haystack:
        return []
    grounded = []
    for contact in contacts:
        digits = re.sub(r"[^\d]", "", contact.number or "")
        if digits and digits in haystack:
            grounded.append(contact)
    return grounded


async def plan_itinerary(state: TripState):
    intent = state.get("intent") or {}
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
        essentials = state.get("essentials") or (existing_plan.get("essentials") if existing_plan else None)
        llm_increment = 0
    else:
        requested_duration = intent.get("duration_days")

        # If the user did not specify a duration, research live consensus
        duration_context = ""
        if requested_duration:
            duration_label = f"{requested_duration} Days (User Requested)"
            duration_context = f"The traveler explicitly requested a {requested_duration}-day itinerary."
        elif existing_model:
            duration_label = f"{len(existing_model)} Days (Preserved from prior session)"
            duration_context = f"Maintaining the established {len(existing_model)}-day schedule."
        else:
            duration_label = "Unspecified (Determine based on destination scale and pace)"
            duration_context = "Determine ideal trip duration based on destination scale, major attractions, and relaxed pacing."

        refinement_context = ""
        if existing_model and intent.get("refinement_summary"):
            refinement_context = f"The user requested this specific refinement: '{intent.get('refinement_summary')}'. Incorporate this while preserving unaffected days."
        elif intent.get("refinement_summary"):
            refinement_context = f"Traveler style, companions, and preferences: '{intent.get('refinement_summary')}'. Tailor daily pace, activities, and dining accordingly."

        emergency_context = await _emergency_search_context(prompt_destination)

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
                hotels=state.get("hotels", "") or "Standard accommodations.",
                weather=state.get("weather", "") or "Seasonal climate.",
                refinement_context=refinement_context or "Initial planning.",
                emergency_context=emergency_context or "No live emergency-contact data was available for this destination.",
            )

            result: Itinerary = await structured_llm.ainvoke([
                SystemMessage(content="You are an expert travel planner. Determine recommended trip length, architect structured day plans, and synthesize a clear trip overview and budget."),
                HumanMessage(content=prompt),
            ])

            days = result.days
            rationale = result.duration_rationale
            summary = result.summary
            estimated_budget = result.estimated_budget
            recommendations = result.recommendations
            followup_suggestions = result.followup_suggestions
            result.essentials.emergency = _ground_emergency_contacts(
                result.essentials.emergency,
                emergency_context,
            )
            if not result.essentials.emergency:
                result.essentials.emergency_note = (
                    "Emergency numbers could not be verified from live sources. "
                    "Confirm them locally on arrival."
                )
            essentials = result.essentials
            generated_destination = result.destination or ""
            image_query = result.image_query
            image_kind = result.image_kind
            llm_increment = 1

        except Exception as e:
            if existing_model:
                days = [ItineraryDay(**d) for d in existing_model]
                rationale = "Retained established itinerary schedule."
                summary = state.get("summary", "")
                estimated_budget = state.get("estimated_budget")
                recommendations = state.get("recommendations", [])
                followup_suggestions = state.get("followup_suggestions", [])
                essentials = state.get("essentials") or (existing_plan.get("essentials") if existing_plan else None)
                llm_increment = 0
            else:
                raise RuntimeError(f"Itinerary failed to generate itinerary for '{prompt_destination}': {e}") from e

    destination = _resolve_plan_destination(
        generated_destination,
        routing_destination,
        flight_destination,
    )

    essentials = _essentials_dict(essentials)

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
