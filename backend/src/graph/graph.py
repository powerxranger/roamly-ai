"""Wires the agents together into the LangGraph workflow with semantic supervisor routing."""

from functools import lru_cache
from langgraph.graph import END, START, StateGraph

from src.agents.advisor_agent import advisor_agent
from src.agents.flight_agent import flight_agent
from src.agents.guardrail_agent import guardrail_agent
from src.agents.hotel_agent import hotel_agent
from src.agents.itinerary_agent import itinerary_agent
from src.agents.router_agent import router_agent
from src.agents.weather_agent import weather_agent
from src.clients.checkpointer import get_checkpointer
from src.graph.state import TravelState
from src.utils.rate_limit import enforce_planning_quota


PLANNING_INTENTS = {
    "initial_planning",
    "refine_itinerary",
    "update_accommodations",
    "update_transit",
}


def scout_fanout(state: TravelState) -> dict:
    """Pass-through coordinator that fans out in parallel to research scouts."""
    return {"response_type": "plan"}


async def planning_quota_guard(state: TravelState) -> dict:
    """Charge the expensive path only, after the router has classified intent."""
    intent = state.get("intent") or {}
    if intent.get("intent_type") in PLANNING_INTENTS:
        await enforce_planning_quota(state.get("user_id", ""))
    return {}


def route_supervisor(state: TravelState) -> str:
    """Determine dynamic execution path based on classified travel intent.

    Path 1 (Out-of-Scope / Guardrail): Short-circuits directly to guardrail agent.
    Path 2 (Local Q&A, recommendations, food, advice): Fast-paths to advisor agent.
    Path 3 (Plan creation or surgical modification): Routes to scout fan-out.
    """
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "initial_planning")

    if intent_type in ("out_of_scope", "clarification_needed"):
        return "guardrail_agent"

    if intent_type == "general_question":
        return "advisor_agent"

    return "scout_fanout"


def build_graph() -> StateGraph:
    """Build the uncompiled graph with dynamic conditional routing."""

    graph = StateGraph(TravelState)

    # 1. Register all nodes
    graph.add_node("router_agent", router_agent)
    graph.add_node("planning_quota_guard", planning_quota_guard)
    graph.add_node("guardrail_agent", guardrail_agent)
    graph.add_node("advisor_agent", advisor_agent)
    graph.add_node("scout_fanout", scout_fanout)
    graph.add_node("flight_agent", flight_agent)
    graph.add_node("hotel_agent", hotel_agent)
    graph.add_node("weather_agent", weather_agent)
    graph.add_node("itinerary_agent", itinerary_agent)

    # 2. START always activates the Lead Supervisor (Router Agent) first
    graph.add_edge(START, "router_agent")

    # 3. Charge the planning quota only after intent is known, then route.
    graph.add_edge("router_agent", "planning_quota_guard")

    # 4. Dynamic Conditional Routing: Guardrail vs Advisor vs Planning Pipeline
    graph.add_conditional_edges(
        "planning_quota_guard",
        route_supervisor,
        {
            "guardrail_agent": "guardrail_agent",
            "advisor_agent": "advisor_agent",
            "scout_fanout": "scout_fanout",
        },
    )

    # 5. Guardrail & Advisor complete directly to END (fast short-circuit paths)
    graph.add_edge("guardrail_agent", END)
    graph.add_edge("advisor_agent", END)

    # 6. Planning Research: Parallel research fan-out from scout_fanout
    graph.add_edge("scout_fanout", "flight_agent")
    graph.add_edge("scout_fanout", "hotel_agent")
    graph.add_edge("scout_fanout", "weather_agent")

    # 7. Barrier Fan-in: wait for research nodes before architecting itinerary
    graph.add_edge("flight_agent", "itinerary_agent")
    graph.add_edge("hotel_agent", "itinerary_agent")
    graph.add_edge("weather_agent", "itinerary_agent")

    # 8. Itinerary Agent completes directly to END
    graph.add_edge("itinerary_agent", END)

    return graph


@lru_cache(maxsize=1)
def get_travel_graph():
    """Compile the graph with the in-memory checkpointer."""
    return build_graph().compile(checkpointer=get_checkpointer())
