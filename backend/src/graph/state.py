"""Shared state passed between every node of the trip graph."""

import operator
from typing import Annotated, Any, Optional, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage


class TripState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], operator.add]
    query: str
    user_id: str
    flights: str
    hotels: str
    weather: str
    itinerary_text: str
    llm_calls: Annotated[int, operator.add]

    # Structured outputs from each step.
    destination: str
    origin: str
    travel_dates: Optional[str]
    intent: Optional[dict[str, Any]]
    flight_data: Optional[dict[str, Any]]
    hotel_data: Optional[list[dict[str, Any]]]
    itinerary_days: Optional[list[dict[str, Any]]]
    weather_data: Optional[dict[str, Any]]
    summary: Optional[str]
    estimated_budget: Optional[str]
    recommendations: Optional[list[str]]
    followup_suggestions: Optional[list[str]]
    image_query: Optional[str]
    image_kind: Optional[str]
    essentials_data: Optional[dict[str, Any]]
    essentials: Optional[dict[str, Any]]
    plan: Optional[dict[str, Any]]
    history: list[str]
    response_type: Optional[str]


def initial_state(query: str, user_id: str = "") -> TripState:
    """Build the empty state the graph starts from."""
    return {
        "messages": [HumanMessage(content=query)],
        "query": query,
        "user_id": user_id,
        "flights": "",
        "hotels": "",
        "weather": "",
        "itinerary_text": "",
        "llm_calls": 0,
        "destination": "",
        "origin": "",
        "travel_dates": None,
        "intent": None,
        "flight_data": None,
        "hotel_data": None,
        "itinerary_days": None,
        "weather_data": None,
        "summary": "",
        "estimated_budget": "",
        "recommendations": [],
        "followup_suggestions": [],
        "image_query": None,
        "image_kind": "none",
        "essentials_data": None,
        "essentials": None,
        "plan": None,
        "history": [],
        "response_type": "plan",
    }
