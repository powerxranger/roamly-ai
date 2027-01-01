"""Combines flights, hotels, weather, essentials, and live web consensus into a structured itinerary and trip summary."""

import asyncio

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.flights import find_flights
from src.agents.hotels import find_hotels
from src.agents.plan_review import review_plan_details
from src.agents.prompts import IMAGE_INTENT_RULES, ITINERARY_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import (
    LLM_MAX_TOKENS_PLAN,
    LLM_REQUEST_TIMEOUT_PLAN,
    LLM_THINKING_PLAN,
)
from src.graph.state import TripState
from src.models.trip import Itinerary, ItineraryDay
from src.utils.budget import (
    budget_marker,
    budget_notes as build_budget_notes,
    budget_total,
    clamp_budget_items_to_cap,
    format_budget,
    reconcile_budget_items,
)
from src.utils.currency import (
    currency_rule,
    normalize_budget_currency,
    resolve_currency,
)
from src.utils.llm_calls import count_llm_calls
from src.utils.logistics import fold_place, is_self_drive_request, route_constraint
from src.utils.place import is_place_like, normalize_place
from src.utils.plan_builder import build_trip_plan


def _cap_for_budget_scope(
    scope: str | None,
    budget_cap_party: float | None,
    traveler_count: int | None,
) -> float | None:
    """Budget cap on the plan's own basis (party total vs per traveler)."""
    if budget_cap_party is None:
        return None
    if str(scope or "unspecified") == "per_person":
        return budget_cap_party / (traveler_count or 1)
    # Total and unspecified plans are enforced as party totals (the common
    # reading of an unqualified budget).
    return budget_cap_party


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


def _overnight_schedule_text(hotel_data, planned_days: int | None) -> str:
    """Expand hotel nights into a per-night base schedule for the prompt."""
    if not planned_days or planned_days < 2:
        return ""
    schedule: list[str] = []
    for hotel in hotel_data or []:
        if not isinstance(hotel, dict):
            continue
        nights = int(hotel.get("nights") or 0)
        base = str(
            hotel.get("city") or hotel.get("location") or hotel.get("name") or ""
        ).strip()
        if nights <= 0 or not base:
            continue
        schedule.extend([base] * nights)
    if not schedule:
        return ""
    trip_nights = planned_days - 1
    lines = [
        f"  - Night {index}: {base}"
        for index, base in enumerate(schedule[:trip_nights], start=1)
    ]
    if len(schedule) != trip_nights:
        lines.append(
            f"  - Note: listed stays total {len(schedule)} nights, but the trip has "
            f"{trip_nights} nights; keep the day count and reconcile the night allocation."
        )
    return "\n".join(lines)


def _resolve_plan_destination(*candidates: str | None) -> str:
    """First structurally valid place wins, with the itinerary's answer first."""
    for candidate in candidates:
        if is_place_like(candidate):
            return normalize_place(candidate)
    return ""


def _day_schedule_issue(days: list[ItineraryDay], expected_days: int | None) -> str:
    """Return a correction message when the day list is empty/miscounted."""
    if not days:
        return "The itinerary returned no days."
    if expected_days and len(days) != expected_days:
        return (
            f"The itinerary returned {len(days)} days but the trip requires exactly "
            f"{expected_days} days (Day 1 through Day {expected_days})."
        )
    numbers = [day.day_number for day in days]
    if numbers != list(range(1, len(days) + 1)):
        return (
            "Day numbers must be sequential starting at 1 through "
            f"{len(days)}; got {numbers}."
        )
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


def _itinerary_constraints_text(
    *,
    days: int | None,
    origin: str,
    currency_rule_text: str,
    route_text: str,
    budget_note: str,
    stay_style: str,
    traveler_count: int | None,
    one_way: bool,
    overnight_bases: str,
    overnight_schedule: str = "",
) -> str:
    """Compute binding trip constraints once so the prompt does not restate rules."""
    lines: list[str] = []
    if days and days > 0:
        nights = max(days - 1, 0)
        unit = "night" if nights == 1 else "nights"
        lines.append(
            f"- Duration: {days} days / {nights} {unit}. Emit Day 1 through "
            f"Day {days}, numbered sequentially, and set duration_days to {days}."
        )
        if nights > 0:
            lines.append(
                f"- Night {nights} is the final night; Day {days} is the departure day "
                "with no new overnight base."
            )
    lines.append(f"- Departure origin: {origin or 'Local or unspecified'}")
    if route_text:
        lines.append(f"- Route Constraint: {route_text}")
    if currency_rule_text:
        lines.append(f"- Currency Rule: {currency_rule_text}")
    lines.append(
        f"- {budget_note}"
        if budget_note
        else "- Budget cap: none stated; keep costs realistic for this trip length."
    )
    if traveler_count:
        lines.append(f"- Travelers: {traveler_count}")
    if stay_style and stay_style != "unspecified":
        lines.append(f"- Stay style: {stay_style}")
    lines.append(
        "- Trip type: One-way (no return journey)."
        if one_way
        else "- Trip type: Round trip / return journey unless Transit Context contains a verified one-way itinerary."
    )
    if overnight_bases:
        lines.append(f"- Authoritative Overnight Bases: {overnight_bases}")
    if overnight_schedule:
        lines.append("- Overnight Schedule (match each day's evening/overnight to its base):")
        lines.append(overnight_schedule)
    return "\n".join(lines)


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
    generated_title = ""
    essentials = None
    image_query = None
    image_kind = "none"
    budget_items_out: list[dict] = []
    budget_notes_out: list[str] = []
    budget_scope_out: str | None = None
    budget_basis_out: str | None = None
    budget_warning_out: str | None = None
    stay_choice_out: str | None = None
    currency_code_out: str | None = None
    traveler_count_out: int | None = None
    one_way_out = bool(intent.get("one_way"))
    replanned_hotels = False
    replanned_transit = False
    flight_data = {}
    flights_text = ""
    hotel_data = None
    hotels_text = ""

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
        if existing_plan:
            budget_items_out = existing_plan.get("budget_items") or []
            budget_notes_out = list(existing_plan.get("budget_notes") or [])
            budget_scope_out = existing_plan.get("budget_scope")
            budget_basis_out = existing_plan.get("budget_basis")
            budget_warning_out = existing_plan.get("budget_warning")
            stay_choice_out = existing_plan.get("stay_choice")
            currency_code_out = existing_plan.get("currency_code")
            traveler_count_out = existing_plan.get("traveler_count")
            one_way_out = bool(existing_plan.get("one_way", False))
        llm_increment = 0
    else:
        requested_duration = intent.get("duration_days")

        if requested_duration:
            duration_label = f"{requested_duration} Days (User Requested)"
            planned_days = int(requested_duration)
        elif existing_model:
            duration_label = f"{len(existing_model)} Days (Preserved from prior session)"
            planned_days = len(existing_model)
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
        budget_amount_raw = intent.get("budget_amount")
        budget_scope = str(intent.get("budget_scope") or "unspecified")
        traveler_count = intent.get("traveler_count")
        try:
            budget_amount = float(budget_amount_raw) if budget_amount_raw is not None else None
        except (TypeError, ValueError):
            budget_amount = None
        if budget_amount is not None and budget_amount <= 0:
            budget_amount = None
        budget_cap_party: float | None = None
        budget_note = ""
        if budget_amount is not None:
            marker = budget_marker(currency).strip()
            if budget_scope == "total":
                budget_cap_party = budget_amount
                scope_text = "total for the whole party"
            elif budget_scope == "per_person":
                scope_text = (
                    f"per person ({traveler_count} traveler{'s' if traveler_count != 1 else ''})"
                    if traveler_count
                    else "per person"
                )
                budget_cap_party = budget_amount * (traveler_count or 1)
            else:
                scope_text = "trip budget cap"
                budget_cap_party = budget_amount
            budget_note = (
                f"Traveler budget cap: {marker}{budget_amount:,.0f} {scope_text}. "
                "Treat this as a hard ceiling: choose a stay, transit option, and paid activities "
                "whose reconciled structured budget total stays at or below the cap."
            )
        flight_data = state.get("flight_data") or {}
        flights_text = state.get("flights", "") or ""
        hotel_data = state.get("hotel_data")
        hotels_text = state.get("hotels", "") or ""

        def _build_prompt() -> tuple[str, str]:
            route_return_city = intent.get("return_city") or flight_data.get("return_city")
            self_drive_round_trip = bool(
                is_self_drive_request(
                    state.get("query", ""), intent.get("refinement_summary", "")
                )
                and (origin or intent.get("origin"))
                and route_return_city
                and fold_place(origin or intent.get("origin"))
                == fold_place(route_return_city)
            )
            route_text = route_constraint(
                prompt_destination or state.get("destination", ""),
                arrival_city=intent.get("arrival_city"),
                return_city=route_return_city,
                self_drive_round_trip=self_drive_round_trip,
            )
            overnight_bases = _overnight_bases_text(hotel_data)
            overnight_schedule = _overnight_schedule_text(hotel_data, planned_days)
            constraints_text = _itinerary_constraints_text(
                days=planned_days,
                origin=origin or str(intent.get("origin") or ""),
                currency_rule_text=currency_rule(currency),
                route_text=route_text,
                budget_note=budget_note,
                stay_style=str(intent.get("stay_style") or "unspecified"),
                traveler_count=traveler_count,
                one_way=bool(intent.get("one_way")),
                overnight_bases=overnight_bases,
                overnight_schedule=overnight_schedule,
            )
            prompt_text = ITINERARY_PROMPT.format(
                destination=prompt_destination,
                query=state.get("query", "") or "Initial plan request.",
                origin=state.get("origin", "") or "Local or unspecified origin",
                requested_duration=duration_label,
                flights=flights_text or "Direct regional transit.",
                hotels=hotels_text or "Standard accommodations.",
                weather=state.get("weather", "") or "Seasonal climate.",
                itinerary_constraints=constraints_text,
                existing_context=existing_context,
                refinement_context=refinement_context or "Initial planning.",
                image_rules=IMAGE_INTENT_RULES,
            )
            return prompt_text, constraints_text

        try:
            structured_llm = get_structured_llm(
                Itinerary,
                max_tokens=LLM_MAX_TOKENS_PLAN,
                timeout=LLM_REQUEST_TIMEOUT_PLAN,
                thinking=LLM_THINKING_PLAN,
            )
            system_message = SystemMessage(
                content="You are an expert travel planner. Use the required trip length, architect structured day plans, and synthesize a clear trip overview and budget."
            )
            expected_days = requested_duration or (len(existing_model) if existing_model else None)

            async def _generate(prompt_text: str) -> tuple[Itinerary, int]:
                draft: Itinerary = await structured_llm.ainvoke([
                    system_message,
                    HumanMessage(content=prompt_text),
                ])
                calls = 1
                schedule_issue = _day_schedule_issue(draft.days or [], expected_days)
                if schedule_issue:
                    try:
                        calls += 1
                        corrected: Itinerary = await structured_llm.ainvoke([
                            system_message,
                            HumanMessage(
                                content=(
                                    f"{prompt_text}\n\nCorrection required: {schedule_issue} "
                                    "Return a complete replacement itinerary containing "
                                    "exactly the required days, numbered sequentially."
                                )
                            ),
                        ])
                        corrected_issue = _day_schedule_issue(
                            corrected.days or [], expected_days
                        )
                        if not corrected_issue:
                            draft = corrected
                            schedule_issue = ""
                    except Exception as schedule_err:
                        print(
                            f"[Itinerary] Day-count retry failed ({schedule_err}); validating first draft."
                        )
                if schedule_issue:
                    raise RuntimeError(
                        f"Itinerary failed schedule validation for '{prompt_destination}': {schedule_issue}"
                    )
                return draft, calls

            prompt, itinerary_constraints = _build_prompt()
            result, llm_increment = await _generate(prompt)

            # Review the finished draft against the request, constraints, and
            # authoritative contexts. Defects rooted in those contexts trigger one
            # upstream re-plan of the flagged stay/transit planner(s) and a fresh
            # itinerary; draft-level defects go to a single repair retry.
            review = await review_plan_details(
                query=state.get("query", ""),
                history=list(state.get("history") or []),
                constraints=itinerary_constraints,
                flight_data=flight_data,
                hotel_data=hotel_data,
                draft=result,
                expected_days=expected_days,
            )
            review_issues = list(review.issues)
            hotel_feedback = (
                list(review.hotel_replan) if intent.get("needs_hotels", True) else []
            )
            transit_feedback = (
                list(review.transit_replan) if intent.get("needs_flights", True) else []
            )
            if hotel_feedback or transit_feedback:
                print(
                    "[Itinerary] Plan review flagged upstream context defect(s); "
                    f"re-planning hotels={len(hotel_feedback)} transit={len(transit_feedback)}."
                )
                replan_state = {
                    **state,
                    "hotel_data": hotel_data,
                    "hotels": hotels_text,
                    "flight_data": flight_data,
                    "flights": flights_text,
                }
                replan_calls = []
                if hotel_feedback:
                    replan_calls.append(
                        ("hotels", find_hotels(dict(replan_state), replan_feedback=hotel_feedback))
                    )
                if transit_feedback:
                    replan_calls.append(
                        (
                            "flights",
                            find_flights(dict(replan_state), replan_feedback=transit_feedback),
                        )
                    )
                outcomes = await asyncio.gather(
                    *(coro for _, coro in replan_calls), return_exceptions=True
                )
                changed_hotel = False
                changed_transit = False
                for (kind, _), outcome in zip(replan_calls, outcomes):
                    if isinstance(outcome, Exception):
                        print(
                            "[Itinerary] Upstream re-plan failed for "
                            f"{kind} ({type(outcome).__name__}: {outcome}); keeping existing context."
                        )
                        continue
                    if kind == "hotels" and outcome.get("hotel_data"):
                        hotel_data = list(outcome["hotel_data"])
                        hotels_text = str(outcome.get("hotels") or hotels_text)
                        changed_hotel = True
                    elif kind == "flights" and outcome.get("flight_data"):
                        flight_data = dict(outcome["flight_data"])
                        flights_text = str(outcome.get("flights") or flights_text)
                        changed_transit = True
                    calls = outcome.get("llm_calls")
                    if isinstance(calls, (int, float)) and not isinstance(calls, bool):
                        llm_increment += int(calls)
                if changed_hotel or changed_transit:
                    replanned_hotels = replanned_hotels or changed_hotel
                    replanned_transit = replanned_transit or changed_transit
                    if changed_hotel:
                        state = {**state, "hotel_data": hotel_data, "hotels": hotels_text}
                    if changed_transit:
                        state = {**state, "flight_data": flight_data, "flights": flights_text}
                    prompt, itinerary_constraints = _build_prompt()
                    result, regen_calls = await _generate(prompt)
                    llm_increment += regen_calls
                    review = await review_plan_details(
                        query=state.get("query", ""),
                        history=list(state.get("history") or []),
                        constraints=itinerary_constraints,
                        flight_data=flight_data,
                        hotel_data=hotel_data,
                        draft=result,
                        expected_days=expected_days,
                    )
                    review_issues = list(review.issues)
                else:
                    # Re-plan failed: fall back to the previous single repair pass.
                    review_issues = (
                        list(review.issues)
                        + list(review.hotel_replan)
                        + list(review.transit_replan)
                    )

            if review_issues:
                print(
                    "[Itinerary] Plan review flagged "
                    f"{len(review_issues)} defect(s); retrying with corrections."
                )
                repair_prompt = (
                    f"{prompt}\n\nCorrection required — an internal review found these "
                    "material defects in your previous draft:\n- "
                    + "\n- ".join(review_issues)
                    + "\nRewrite the COMPLETE itinerary as a new JSON object fixing every "
                    "defect above while keeping what already works. Do not resolve a defect "
                    "by dropping an explicitly requested destination city, day trip, "
                    "interest, or transport mode — keep the request and adjust the "
                    "surrounding days, timing, or pacing instead (for example, schedule a "
                    "requested final-day trip with explicit departure/return times and "
                    "flight timing, or state the realistic trade-off while still "
                    "scheduling it). Keep exactly "
                    f"{expected_days or len(result.days or [])} days numbered sequentially "
                    "and stay consistent with the Transit, Accommodation, and Climate "
                    "Contexts."
                )
                try:
                    llm_increment += 1
                    repaired: Itinerary = await structured_llm.ainvoke([
                        system_message,
                        HumanMessage(content=repair_prompt),
                    ])
                    repair_schedule_issue = _day_schedule_issue(
                        repaired.days or [], expected_days
                    )
                    if repair_schedule_issue:
                        print(
                            "[Itinerary] Repair draft failed day-count validation "
                            f"({repair_schedule_issue}); keeping prior draft."
                        )
                    else:
                        result = repaired
                except Exception as repair_err:
                    print(
                        "[Itinerary] Plan-review repair retry failed "
                        f"({repair_err}); keeping prior draft."
                    )

            hotel_data = state.get("hotel_data")
            if budget_amount is not None and budget_cap_party is not None:
                days_for_budget = result.days or []
                nights_for_budget = max(len(days_for_budget) - 1, 0)
                items_for_budget = [
                    item.model_dump() for item in (result.budget_items or [])
                ]
                reconciled_total = budget_total(
                    items_for_budget,
                    hotel_data=hotel_data,
                    total_nights=nights_for_budget,
                    selected_stay=result.stay_choice,
                    budget_scope=result.budget_scope,
                    traveler_count=traveler_count,
                )
                if reconciled_total is not None:
                    cap_for_items = _cap_for_budget_scope(
                        result.budget_scope, budget_cap_party, traveler_count
                    )
                    if (
                        cap_for_items is not None
                        and reconciled_total > cap_for_items + 0.01
                    ):
                        marker = budget_marker(currency)
                        correction = (
                            f"\n\nCorrection required: the reconciled structured budget totals "
                            f"{marker}{reconciled_total:,.0f} on the plan's basis, which exceeds the "
                            f"traveler's cap for that basis ({marker}{cap_for_items:,.0f}). Rebuild the "
                            "plan within the cap: choose the cheapest suitable stay from the "
                            "Accommodation Context and set stay_choice to its exact name, use the "
                            "cheapest viable transit option from the Transit Context, and trim optional "
                            "paid activities. Keep the same number of days and requested destinations; "
                            "the reconciled total must be at or below the cap."
                        )
                        try:
                            retry_result: Itinerary = await structured_llm.ainvoke([
                                system_message,
                                HumanMessage(content=f"{prompt}{correction}"),
                            ])
                            retry_days = retry_result.days or []
                            retry_total = budget_total(
                                [item.model_dump() for item in (retry_result.budget_items or [])],
                                hotel_data=hotel_data,
                                total_nights=max(len(retry_days) - 1, 0),
                                selected_stay=retry_result.stay_choice,
                                budget_scope=retry_result.budget_scope,
                                traveler_count=traveler_count,
                            )
                            retry_cap = _cap_for_budget_scope(
                                retry_result.budget_scope,
                                budget_cap_party,
                                traveler_count,
                            )
                            # Accept the retry only when it actually meets the cap.
                            if (
                                retry_total is not None
                                and retry_cap is not None
                                and retry_total <= retry_cap + 0.01
                                and not _day_schedule_issue(retry_result.days or [], expected_days)
                            ):
                                result = retry_result
                                llm_increment += 1
                            else:
                                print(
                                    "[Itinerary] Budget-cap retry still exceeded the cap; "
                                    "keeping the better draft and trimming soft items."
                                )
                        except Exception as retry_err:
                            print(
                                f"[Itinerary] Budget-cap retry failed ({retry_err}); keeping first draft."
                            )

            days = result.days or []
            rationale = ""
            summary = result.summary
            budget_item_dicts = [item.model_dump() for item in (result.budget_items or [])]
            budget_nights = max(len(days) - 1, 0)
            reconciled_items = reconcile_budget_items(
                budget_item_dicts,
                hotel_data=hotel_data,
                total_nights=budget_nights,
                selected_stay=result.stay_choice,
                budget_scope=result.budget_scope,
                traveler_count=traveler_count,
            )
            if budget_amount is not None and budget_cap_party is not None:
                cap_final = _cap_for_budget_scope(
                    result.budget_scope, budget_cap_party, traveler_count
                )
                if cap_final is not None:
                    bounded_items, trimmed = clamp_budget_items_to_cap(
                        reconciled_items,
                        cap=cap_final,
                        hotel_data=hotel_data,
                        total_nights=budget_nights,
                        selected_stay=result.stay_choice,
                        budget_scope=result.budget_scope,
                        traveler_count=traveler_count,
                    )
                    reconciled_items = bounded_items
                    budget_item_dicts = bounded_items
                    final_total = round(
                        sum(item["amount"] for item in reconciled_items), 2
                    )
                    if final_total > cap_final + 0.01:
                        budget_warning_out = (
                            "Estimated costs still exceed the stated budget cap "
                            "after trimming optional items. Review the stays and transport."
                        )
                        print(
                            f"[Itinerary] Budget cap still exceeded after trimming soft "
                            f"items ({final_total:,.2f} > {cap_final:,.2f})."
                        )
                    elif trimmed:
                        print(
                            "[Itinerary] Trimmed optional budget items to fit the cap."
                        )
            structured_budget = format_budget(
                budget_item_dicts,
                basis=result.budget_basis,
                currency=currency,
                hotel_data=hotel_data,
                total_nights=budget_nights,
                selected_stay=result.stay_choice,
                budget_scope=result.budget_scope,
                traveler_count=traveler_count,
            )
            estimated_budget = structured_budget or normalize_budget_currency(
                result.estimated_budget, currency_hint=currency
            )
            budget_items_out = reconciled_items
            budget_notes_out = build_budget_notes(
                budget_item_dicts,
                hotel_data=hotel_data,
                total_nights=budget_nights,
                selected_stay=result.stay_choice,
                flight_data=state.get("flight_data"),
                traveler_count=traveler_count,
                budget_scope=result.budget_scope,
                currency=currency,
            )
            if budget_item_dicts:
                budget_scope_out = result.budget_scope
                budget_basis_out = result.budget_basis
                stay_choice_out = result.stay_choice
            currency_code_out = currency
            traveler_count_out = traveler_count
            recommendations = result.recommendations
            followup_suggestions = result.followup_suggestions
            essentials = state.get("essentials")
            if not essentials and intent_type != "new_trip" and existing_plan:
                essentials = existing_plan.get("essentials")
            generated_destination = result.destination or ""
            generated_title = result.destination_title or ""
            image_query = result.image_query
            image_kind = result.image_kind

        except Exception as e:
            if existing_model and intent_type not in {
                "new_trip",
                "edit_itinerary",
                "change_hotels",
                "change_transit",
            }:
                days = [ItineraryDay(**d) for d in existing_model]
                rationale = "Retained established itinerary schedule."
                summary = state.get("summary", "")
                estimated_budget = state.get("estimated_budget")
                recommendations = state.get("recommendations", [])
                followup_suggestions = state.get("followup_suggestions", [])
                essentials = state.get("essentials")
                if not essentials and intent_type != "new_trip" and existing_plan:
                    essentials = existing_plan.get("essentials")
                if existing_plan:
                    budget_items_out = existing_plan.get("budget_items") or []
                    budget_notes_out = list(existing_plan.get("budget_notes") or [])
                    budget_scope_out = existing_plan.get("budget_scope")
                    budget_basis_out = existing_plan.get("budget_basis")
                    budget_warning_out = existing_plan.get("budget_warning")
                    stay_choice_out = existing_plan.get("stay_choice")
                    currency_code_out = existing_plan.get("currency_code")
                    traveler_count_out = existing_plan.get("traveler_count")
                    one_way_out = bool(existing_plan.get("one_way", False))
                llm_increment = 0
            else:
                raise RuntimeError(f"Itinerary failed to generate itinerary for '{prompt_destination}': {e}") from e

    existing_title = ""
    if isinstance(existing_plan, dict) and intent_type != "new_trip":
        existing_title = str(existing_plan.get("destination_title") or "")
    destination = _resolve_plan_destination(
        generated_title,
        generated_destination,
        existing_title,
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
        travel_start_date=state.get("travel_start_date") or intent.get("travel_start_date"),
        travel_end_date=state.get("travel_end_date") or intent.get("travel_end_date"),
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
        currency_code=currency_code_out,
        budget_scope=budget_scope_out,
        budget_basis=budget_basis_out,
        budget_items=budget_items_out,
        budget_notes=budget_notes_out,
        budget_warning=budget_warning_out,
        stay_choice=stay_choice_out,
        traveler_count=traveler_count_out,
        one_way=one_way_out,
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

    output = {
        "destination": destination,
        "itinerary_days": model_dicts,
        "itinerary_text": formatted_itinerary,
        "summary": summary,
        "estimated_budget": estimated_budget,
        "recommendations": recommendations,
        "followup_suggestions": followup_suggestions,
        "image_query": image_query,
        "image_kind": image_kind,
        # Essentials are written by the parallel essentials lane and attached in
        # finalize_plan; the trip branch must not also write the same channel in
        # the same graph step (LangGraph rejects concurrent last-value writes).
        "plan": structured_plan,
        "response_type": "plan",
        "messages": [AIMessage(content=formatted_answer)],
        "llm_calls": count_llm_calls(llm_increment),
    }
    if replanned_hotels:
        output["hotel_data"] = hotel_data
        output["hotels"] = hotels_text
    if replanned_transit:
        output["flight_data"] = flight_data
        output["flights"] = flights_text
    return output
