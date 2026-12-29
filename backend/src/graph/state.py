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
    travel_start_date: Optional[str]
    travel_end_date: Optional[str]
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
    essentials: Optional[dict[str, Any]]
    plan: Optional[dict[str, Any]]
    history: list[str]
    response_type: Optional[str]
    answer_source: Optional[str]
    skip_quota: bool


class PlanBranchState(TypedDict, total=False):
    """State for the trip-plan branch subgraph.

    Mirrors TripState minus the essentials channels: essentials runs as a
    sibling lane in the parent graph, so keeping those keys out of the branch
    lets the two concurrent lanes write independently before finalize joins
    them.
    """

    messages: Annotated[list[AnyMessage], operator.add]
    query: str
    user_id: str
    destination: str
    origin: str
    travel_dates: Optional[str]
    travel_start_date: Optional[str]
    travel_end_date: Optional[str]
    intent: Optional[dict[str, Any]]
    flights: str
    hotels: str
    weather: str
    itinerary_text: str
    llm_calls: Annotated[int, operator.add]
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
    plan: Optional[dict[str, Any]]
    history: list[str]
    response_type: Optional[str]


class PlanBranchInput(TypedDict, total=False):
    """Input passed from the parent graph into the trip-plan branch.

    Messages and LLM-call counters are intentionally excluded so the branch
    starts those accumulators fresh; otherwise returning the branch state would
    double-count the parent's conversation history and call totals.
    """

    query: str
    user_id: str
    destination: str
    origin: str
    travel_dates: Optional[str]
    travel_start_date: Optional[str]
    travel_end_date: Optional[str]
    intent: Optional[dict[str, Any]]
    flights: str
    hotels: str
    weather: str
    itinerary_text: str
    flight_data: Optional[dict[str, Any]]
    hotel_data: Optional[list[dict[str, Any]]]
    weather_data: Optional[dict[str, Any]]
    itinerary_days: Optional[list[dict[str, Any]]]
    summary: Optional[str]
    estimated_budget: Optional[str]
    recommendations: Optional[list[str]]
    followup_suggestions: Optional[list[str]]
    image_query: Optional[str]
    image_kind: Optional[str]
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
        "travel_start_date": None,
        "travel_end_date": None,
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
        "essentials": None,
        "plan": None,
        "history": [query] if query else [],
        "response_type": "plan",
        "answer_source": None,
        "skip_quota": False,
    }
