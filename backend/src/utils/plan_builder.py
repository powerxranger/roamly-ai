"""Pure Pydantic assembler for TripPlan. Zero regex matching or string scraping."""

from typing import Any
from src.models.trip import (
    Essentials,
    TransitInfo,
    Hotel,
    ItineraryDay,
    TripPlan,
    Weather,
)


def build_trip_plan(
    destination: str,
    overview_summary: str,
    estimated_budget: str | None = None,
    recommendations: list[str] | None = None,
    origin: str | None = None,
    travel_dates: str | None = None,
    travel_start_date: str | None = None,
    travel_end_date: str | None = None,
    flight_data: dict[str, Any] | None = None,
    hotel_data: list[dict[str, Any]] | None = None,
    itinerary_data: list[dict[str, Any]] | None = None,
    weather_data: dict[str, Any] | None = None,
    duration_days: int | None = None,
    followup_suggestions: list[str] | None = None,
    essentials: dict[str, Any] | None = None,
    currency_code: str | None = None,
    budget_scope: str | None = None,
    budget_basis: str | None = None,
    budget_warning: str | None = None,
    budget_items: list[dict[str, Any]] | None = None,
    budget_notes: list[str] | None = None,
    stay_choice: str | None = None,
    traveler_count: int | None = None,
    one_way: bool = False,
) -> dict[str, Any]:
    """Assemble a typed TripPlan directly from structured agent outputs (No regex)."""

    flights = TransitInfo(**(flight_data or {}))
    if origin and not flights.origin:
        flights.origin = origin
    hotels = [Hotel(**h) for h in (hotel_data or [])]
    itinerary_days = [ItineraryDay(**d) for d in (itinerary_data or [])]
    weather = Weather(**(weather_data or {}))
    essentials_model = Essentials(**essentials) if essentials else None

    days_count = len(itinerary_days) or duration_days or 0
    duration_label = f"{days_count} {'Day' if days_count == 1 else 'Days'}" if days_count else ""

    plan = TripPlan(
        destination_title=destination or "",
        origin=origin,
        travel_dates=travel_dates,
        travel_start_date=travel_start_date,
        travel_end_date=travel_end_date,
        duration_days=days_count or None,
        duration_label=duration_label,
        currency_code=currency_code,
        estimated_budget=estimated_budget,
        budget_scope=budget_scope,
        budget_basis=budget_basis,
        budget_warning=budget_warning,
        traveler_count=traveler_count,
        one_way=one_way,
        stay_choice=stay_choice,
        budget_items=budget_items or [],
        budget_notes=budget_notes or [],
        overview_summary=overview_summary or (f"Travel plan for {destination}." if destination else ""),
        flights=flights,
        hotels=hotels,
        itinerary_days=itinerary_days,
        weather=weather,
        recommendations=recommendations or [],
        followup_suggestions=followup_suggestions or [],
        essentials=essentials_model,
    )

    return plan.model_dump()
