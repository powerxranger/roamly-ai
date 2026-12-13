"""Wires the steps together into the LangGraph workflow."""

from functools import lru_cache
from langgraph.graph import END, START, StateGraph

from src.agents.advice import answer_question
from src.agents.essentials import research_essentials
from src.agents.flights import find_flights
from src.agents.hotels import find_hotels
from src.agents.itinerary import plan_itinerary
from src.agents.quick_reply import quick_reply
from src.agents.router import classify_intent
from src.agents.weather import check_weather
from src.clients.checkpointer import get_checkpointer
from src.graph.state import TripState
from src.utils.rate_limit import charge_plan_quota


PLANNING_INTENTS = {
    "new_trip",
    "edit_itinerary",
    "change_hotels",
    "change_transit",
}


def research(state: TripState) -> dict:
    """Pass-through step that fans out to the research steps in parallel."""
    return {"response_type": "plan"}


async def check_quota(state: TripState) -> dict:
    """Charge the expensive path only, after the router has classified intent."""
    intent = state.get("intent") or {}
    if intent.get("intent_type") in PLANNING_INTENTS:
        await charge_plan_quota(state.get("user_id", ""))
    return {}


def choose_path(state: TripState) -> str:
    """Determine dynamic execution path based on classified travel intent.

    Quick reply: short-circuits to the quick reply step.
    Advice: fast path for local Q&A and recommendations.
    Planning: routes to the research steps.
    """
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "new_trip")

    if intent_type in ("off_topic", "needs_details"):
        return "quick_reply"

    if intent_type == "question":
        return "advice"

    return "research"


def build_graph() -> StateGraph:
    """Build the uncompiled graph with dynamic conditional routing."""

    graph = StateGraph(TripState)

    # 1. Register all nodes
    graph.add_node("router", classify_intent)
    graph.add_node("check_quota", check_quota)
    graph.add_node("quick_reply", quick_reply)
    graph.add_node("advice", answer_question)
    graph.add_node("research", research)
    graph.add_node("flights", find_flights)
    graph.add_node("hotels", find_hotels)
    graph.add_node("weather", check_weather)
    graph.add_node("essentials", research_essentials)
    graph.add_node("itinerary", plan_itinerary)

    # 2. START always activates the router first
    graph.add_edge(START, "router")

    # 3. Charge the planning quota only after intent is known, then route.
    graph.add_edge("router", "check_quota")

    # 4. Route to a quick reply, advice, or planning
    graph.add_conditional_edges(
        "check_quota",
        choose_path,
        {
            "quick_reply": "quick_reply",
            "advice": "advice",
            "research": "research",
        },
    )

    # 5. Quick reply and advice finish directly at END
    graph.add_edge("quick_reply", END)
    graph.add_edge("advice", END)

    # 6. Planning: fan out to the research steps
    graph.add_edge("research", "flights")
    graph.add_edge("research", "hotels")
    graph.add_edge("research", "weather")
    graph.add_edge("research", "essentials")

    # 7. Barrier: wait for every research step before the itinerary
    graph.add_edge("flights", "itinerary")
    graph.add_edge("hotels", "itinerary")
    graph.add_edge("weather", "itinerary")
    graph.add_edge("essentials", "itinerary")

    # 8. The itinerary finishes the run
    graph.add_edge("itinerary", END)

    return graph


@lru_cache(maxsize=1)
def get_travel_graph():
    """Compile the graph with the in-memory checkpointer."""
    return build_graph().compile(checkpointer=get_checkpointer())
