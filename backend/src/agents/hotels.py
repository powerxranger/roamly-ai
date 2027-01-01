"""Finds hotel options for the destination through Tavily and emits structured Pydantic models."""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import HOTELS_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_RESEARCH
from src.graph.state import TripState
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import HotelList, Hotel
from src.utils.agent_messages import HOTELS_STATUS_MESSAGE
from src.utils.budget import (
    budget_marker,
    nightly_rate_midpoint,
    stay_budget_nightly_cap,
)
from src.utils.currency import currency_rule, resolve_currency
from src.utils.llm_calls import count_llm_calls
from src.utils.logistics import (
    align_hotels_to_route,
    fold_place,
    hotel_city_conflicts,
    hotel_matches_city,
    is_self_drive_request,
    route_constraint,
)
from src.utils.provenance import LIVE_SEARCH, MODEL_KNOWLEDGE, source_label
from src.utils.redaction import redact_secrets

def _hotel_quality_issues(
    hotels: list[Hotel],
    *,
    stay_style: str,
    total_nights: int | None,
    nightly_cap: float | None = None,
    multi_city: bool = False,
    arrival_city: str | None = None,
    return_city: str | None = None,
) -> list[str]:
    """Return policy violations to fix in one retry (empty when acceptable)."""
    issues: list[str] = []
    style = str(stay_style or "unspecified").strip().lower()
    if style not in {"budget", "mid_range", "luxury"}:
        style = "unspecified"

    if not hotels:
        return [
            "The hotel list is empty. Return concrete accommodation options for the trip."
        ]

    multi_base = multi_city or any(
        str(getattr(h, "city", None) or "").strip() for h in hotels
    ) or len([h for h in hotels if h.nights]) > 1
    if multi_base:
        missing_base = [
            hotel.name
            for hotel in hotels
            if not str(hotel.city or "").strip() or not hotel.nights
        ]
        if missing_base:
            issues.append(
                "Every stay on this multi-base trip needs a city and nights count: "
                + ", ".join(missing_base)
            )
        if total_nights and len(hotels) > 1:
            nights_sum = sum(int(hotel.nights or 0) for hotel in hotels)
            if nights_sum != total_nights:
                issues.append(
                    f"Stay nights sum to {nights_sum}, but the trip has "
                    f"{total_nights} nights. Adjust the nights so they sum to {total_nights}."
                )
        if arrival_city and not hotel_matches_city(hotels[0].model_dump(), arrival_city):
            issues.append(
                f"The first stay must be in the arrival city {arrival_city}; "
                f"got {hotels[0].city or hotels[0].location or hotels[0].name}."
            )
        if return_city and not hotel_matches_city(hotels[-1].model_dump(), return_city):
            issues.append(
                f"The final stay must be in the return city {return_city}; "
                f"got {hotels[-1].city or hotels[-1].location or hotels[-1].name}."
            )
    elif len(hotels) < 3:
        issues.append(
            f"A single-city trip needs 3 hotel options; got {len(hotels)}."
        )

    seen_names: set[str] = set()
    duplicate_names: list[str] = []
    for hotel in hotels:
        key = " ".join(str(hotel.name or "").lower().split())
        if not key:
            continue
        if key in seen_names and hotel.name not in duplicate_names:
            duplicate_names.append(hotel.name)
        seen_names.add(key)
    if duplicate_names:
        issues.append(
            "Each stay entry must be a different property; remove duplicate hotel "
            "entries (" + ", ".join(duplicate_names) + ") and give the repeated "
            "stop its own stay."
        )

    if style != "luxury":
        luxury = [
            hotel.name
            for hotel in hotels
            if str(hotel.tier or "").strip().lower() == "luxury"
        ]
        if luxury:
            detail = {
                "budget": "the trip is budget-tier",
                "mid_range": "the trip is mid-range",
            }.get(style, "no luxury tier was requested")
            issues.append(
                f"Luxury stays are not allowed because {detail}: "
                + ", ".join(luxury)
                + ". Replace them with comfortable mid-range, boutique, or value stays."
            )
    else:
        value = [
            hotel.name
            for hotel in hotels
            if str(hotel.tier or "").strip().lower() == "value"
        ]
        if value:
            issues.append(
                "Value-tier stays do not fit this luxury request: "
                + ", ".join(value)
                + ". Replace them with upscale options."
            )

    base_cities = [
        str(hotel.city).strip() for hotel in hotels if str(hotel.city or "").strip()
    ]
    if len(base_cities) > 1:
        for hotel in hotels:
            for other_city in hotel_city_conflicts(hotel.model_dump(), base_cities):
                issues.append(
                    f"Hotel '{hotel.name}' is assigned to {hotel.city} but its name or "
                    f"location mentions {other_city}, another base on this trip. Pick a "
                    f"stay that is actually in {hotel.city} and keep its name, city, and "
                    f"location consistent."
                )

    if nightly_cap is not None and nightly_cap > 0:
        over_cap = []
        for hotel in hotels:
            midpoint = nightly_rate_midpoint(hotel.price_range)
            if midpoint is not None and midpoint > nightly_cap + 0.01:
                over_cap.append(f"{hotel.name} (~{midpoint:,.0f}/night)")
        if over_cap:
            issues.append(
                f"These stays exceed the affordable stay share of the trip budget "
                f"(about {nightly_cap:,.0f}/night for this trip length): "
                + ", ".join(over_cap)
                + ". Replace them with cheaper options within the cap."
            )
    return issues


def _normalize_single_city_options(
    hotels: list[Hotel], *, multi_city_expected: bool
) -> list[Hotel]:
    """Treat same-city entries on a single-city trip as alternatives, not bases.

    The model occasionally returns three single-city options with city/nights
    filled in (especially on change_hotels edits). Left as-is, the budget
    reconciliation would sum all three options as if they were sequential
    overnight bases. On a single-city trip they are alternatives for the same
    nights, so clear per-base fields and let stay_choice pick the priced stay.
    """
    if multi_city_expected or not hotels:
        return hotels
    named_cities = {
        fold_place(hotel.city) for hotel in hotels if str(hotel.city or "").strip()
    }
    if len(named_cities) > 1:
        # A loop/multi-base route (e.g. city A -> B -> A) is not a single-city
        # option list even when arrival == return.
        return hotels
    normalized: list[Hotel] = []
    changed = False
    for hotel in hotels:
        update: dict = {}
        if str(hotel.city or "").strip():
            update["city"] = None
        if hotel.nights is not None:
            update["nights"] = None
        if update:
            changed = True
            normalized.append(hotel.model_copy(update=update))
        else:
            normalized.append(hotel)
    return normalized if changed else hotels


async def find_hotels(state: TripState, replan_feedback: list[str] | None = None):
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
    if refinement and query and query not in refinement:
        stay_preferences = f"{refinement}. Traveler request: {query}"
    origin = state.get("origin") or intent.get("origin") or ""
    if origin and origin.lower() not in stay_preferences.lower():
        stay_preferences = f"Trip origin: {origin}. {stay_preferences}"
    stay_style = str(intent.get("stay_style") or "unspecified")
    if stay_style != "unspecified":
        stay_preferences = f"{stay_preferences} (stay tier: {stay_style})"
    currency = resolve_currency(intent.get("currency_code"), query=query)
    arrival_city = str(intent.get("arrival_city") or "").strip()
    return_city = str(intent.get("return_city") or "").strip()
    self_drive_round_trip = bool(
        is_self_drive_request(query, refinement)
        and origin
        and return_city
        and fold_place(origin) == fold_place(return_city)
    )
    route_text = route_constraint(
        destination,
        arrival_city=arrival_city or None,
        return_city=return_city or None,
        self_drive_round_trip=self_drive_round_trip,
    )
    multi_city_expected = bool(
        arrival_city
        and return_city
        and fold_place(arrival_city) != fold_place(return_city)
    )

    duration_days = intent.get("duration_days")
    total_nights = duration_days - 1 if isinstance(duration_days, int) and duration_days > 1 else None
    if total_nights:
        trip_length = f"{duration_days} days / {total_nights} nights"
        nights_rule = f"the trip's total of {total_nights} nights"
    else:
        trip_length = "not specified"
        nights_rule = "the trip's total nights"

    try:
        budget_amount = float(intent.get("budget_amount") or 0)
    except (TypeError, ValueError):
        budget_amount = 0.0
    budget_scope = str(intent.get("budget_scope") or "unspecified")
    traveler_count = intent.get("traveler_count")
    nightly_cap = stay_budget_nightly_cap(
        budget_amount, budget_scope, traveler_count, total_nights
    )
    if budget_amount > 0:
        marker = budget_marker(currency).strip()
        if budget_scope == "total":
            scope_text = "total for the party"
        elif budget_scope == "per_person":
            scope_text = "per person"
        else:
            scope_text = "trip budget"
        stay_preferences = (
            f"{stay_preferences} Traveler trip budget cap: {marker}{budget_amount:,.0f} "
            f"{scope_text} for {trip_length}. All recommended stays must fit comfortably "
            "inside this cap alongside flights, meals, and activities; prefer affordable "
            "options when the cap is tight."
        )

    search_context = ""
    search_query = intent.get("hotel_search_query")
    if not search_query:
        search_query = f"hotels accommodations in {destination} {stay_preferences} rates"

    hotel_source = MODEL_KNOWLEDGE
    try:
        hotel_search_results = await tavily_mcp_search(search_query)
        if hotel_search_results:
            search_context = str(hotel_search_results)
            hotel_source = LIVE_SEARCH
        else:
            print("[Hotels] Live web search returned no results. Falling back to model accommodation knowledge...")
            search_context = (
                f"No live web search results were available for {destination}. "
                "Use general model knowledge for well-known accommodation options, "
                "do not invent live rates, and keep all currency and policy rules."
            )
    except Exception as search_err:
        print(f"[Hotels] Live web search unavailable ({redact_secrets(search_err)}). Falling back to model accommodation knowledge...")
        search_context = (
            f"No live web search results were available for {destination}. "
            "Use general model knowledge for well-known accommodation options, "
            "do not invent live rates, and keep all currency and policy rules."
        )

    llm_increment = 0
    try:
        structured_llm = get_structured_llm(
            HotelList, max_tokens=LLM_MAX_TOKENS_RESEARCH
        )
        prompt = HOTELS_PROMPT.format(
            destination=destination,
            trip_length=trip_length,
            nights_rule=nights_rule,
            stay_preferences=stay_preferences,
            currency_rule=currency_rule(currency),
            route_constraint=route_text,
            hotel_data=search_context,
        )
        replan_note = ""
        feedback = [
            str(item).strip()
            for item in (replan_feedback or [])
            if str(item or "").strip()
        ]
        if feedback:
            replan_note = (
                "\n\nUpstream re-plan required — an internal review found these material "
                "defects in the previous stay plan:\n- "
                + "\n- ".join(item[:280] for item in feedback[:3])
                + "\nRebuild the complete stay list to fix every defect above while keeping "
                "all explicitly requested destination cities, stay style/type, budget cap, "
                "total nights, and transport mode. Do not resolve a defect by dropping a "
                "requested city, day trip, interest, or transport mode; adjust the overnight "
                "bases, night allocation, or intermediate stops instead. For road trips, check "
                "every consecutive driving leg (including from the trip origin to the first "
                "base and from the last base back to the origin) against realistic daily limits "
                "of about 4-5 hours; add intermediate overnight stops on longer legs instead "
                "of leaving an 8+ hour driving day."
            )
        system_message = SystemMessage(
            content="You are an expert travel assistant. Emit structured hotel options with nightly rates in the single currency specified in the prompt."
        )

        result: HotelList = await structured_llm.ainvoke([
            system_message,
            HumanMessage(content=f"{prompt}{replan_note}"),
        ])
        llm_increment = 1
        result.hotels = _normalize_single_city_options(
            result.hotels, multi_city_expected=multi_city_expected
        )

        issues = _hotel_quality_issues(
            result.hotels,
            stay_style=stay_style,
            total_nights=total_nights,
            nightly_cap=nightly_cap,
            multi_city=multi_city_expected,
            arrival_city=None if self_drive_round_trip else (arrival_city or None),
            return_city=None if self_drive_round_trip else (return_city or None),
        )
        if issues:
            previous = "; ".join(
                f"{hotel.name} ({hotel.tier}, {hotel.city or 'same city'}, "
                f"{hotel.nights if hotel.nights else 'no nights'})"
                for hotel in result.hotels
            )
            correction = (
                "Correction required before returning the final hotel list.\n"
                f"Previous draft: {previous}\n"
                "Fix every issue below and return a complete replacement list "
                "that satisfies the route constraint, policy, and every issue below:\n- "
                + "\n- ".join(issues)
            )
            print(f"[Hotels] Retrying stay selection: {'; '.join(issues)}")
            try:
                llm_increment = 2
                retry_result: HotelList = await structured_llm.ainvoke([
                    system_message,
                    HumanMessage(content=f"{prompt}{replan_note}\n\n{correction}"),
                ])
                retry_result.hotels = _normalize_single_city_options(
                    retry_result.hotels, multi_city_expected=multi_city_expected
                )
                retry_issues = _hotel_quality_issues(
                    retry_result.hotels,
                    stay_style=stay_style,
                    total_nights=total_nights,
                    nightly_cap=nightly_cap,
                    multi_city=multi_city_expected,
                    arrival_city=None if self_drive_round_trip else (arrival_city or None),
                    return_city=None if self_drive_round_trip else (return_city or None),
                )
                if len(retry_issues) < len(issues):
                    result = retry_result
            except Exception as retry_err:
                print(f"[Hotels] Stay-selection retry failed ({retry_err}); keeping first list.")

        if not result.hotels:
            raise RuntimeError("Hotel model returned no usable stays.")
        hotel_dicts, reordered = align_hotels_to_route(
            [h.model_dump() for h in result.hotels],
            arrival_city=None if self_drive_round_trip else (arrival_city or None),
            return_city=None if self_drive_round_trip else (return_city or None),
        )
        if reordered:
            print(
                "[Hotels] Reordered stays to match route endpoints "
                f"({arrival_city or '?'} -> {return_city or '?'})."
            )
        hotels = [Hotel(**h) for h in hotel_dicts]
        for hotel in hotels:
            hotel.source = hotel_source

    except Exception as e:
        if existing_model and intent_type not in {
            "new_trip",
            "change_hotels",
            "edit_itinerary",
        }:
            hotels = [Hotel(**h) for h in existing_model]
        else:
            raise RuntimeError(f"Hotels failed to research accommodations for '{destination}': {e}") from e

    model_dicts = [h.model_dump() for h in hotels]

    hotel_blocks = []
    for h in hotels:
        h_lines = [f"### {h.tier}: **{h.name}**"]
        if h.city:
            base = f"{h.city} ({h.nights} nights)" if h.nights else h.city
            h_lines.append(f"- Base: {base}")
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
    output_source = next((hotel.source for hotel in hotels if hotel.source), None)
    if output_source:
        formatted_text = f"Data Source: {source_label(output_source)}\n\n{formatted_text}"

    return {
        "hotel_data": model_dicts,
        "hotels": formatted_text,
        "messages": [
            AIMessage(content=HOTELS_STATUS_MESSAGE)
        ],
        "llm_calls": count_llm_calls(llm_increment),
    }
