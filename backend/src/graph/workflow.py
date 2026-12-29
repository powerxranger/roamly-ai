"""Wires the steps together into the LangGraph workflow.

Planning runs two lanes in parallel from the same starting point:

* trip_branch (subgraph): flights, hotels, and weather in parallel, then itinerary
* essentials lane: destination essentials research

The router pins the route's arrival city and flight-home city up front, so
flights, hotels, and the itinerary all receive the same endpoints without
waiting for each other. ``essentials`` starts at the same time as the research
agents and runs for the whole pipeline. ``itinerary`` only runs once flights,
hotels, and weather are ready. The final ``finalize`` node joins both lanes and
attaches essentials to the plan.
"""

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
from src.graph.state import PlanBranchInput, PlanBranchState, TripState
from src.utils.rate_limit import charge_plan_quota


PLANNING_INTENTS = {
    "new_trip",
    "edit_itinerary",
    "change_hotels",
    "change_transit",
}


def start_planning(state: TripState) -> dict:
    """Pass-through node that starts both planning lanes together."""
    return {}


async def enforce_planning_quota(state: TripState) -> dict:
    """Charge the expensive planning path only, after the router classified intent."""
    if state.get("skip_quota"):
        return {}
    intent = state.get("intent") or {}
    if intent.get("intent_type") in PLANNING_INTENTS:
        await charge_plan_quota(state.get("user_id", ""))
    return {}


def choose_path(state: TripState) -> str:
    """Determine dynamic execution path based on classified travel intent.

    Quick reply: short-circuits to the quick reply step (including impossible
    mode/route requests such as driving across an ocean).
    Advice: fast path for local Q&A and recommendations.
    Planning: routes to the fan-out node that starts both planning lanes.
    """
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "new_trip")

    if intent_type in ("off_topic", "needs_details", "infeasible"):
        return "quick_reply"

    if intent_type == "question":
        return "advice"

    return "plan"


async def finalize_plan(state: TripState) -> dict:
    """Join both planning lanes and attach the completed essentials block."""
    plan = state.get("plan")
    if not plan:
        return {}

    intent_type = (state.get("intent") or {}).get("intent_type", "new_trip")
    essentials = state.get("essentials")
    if essentials is None and intent_type != "new_trip":
        # Component-only edits skip essentials research; keep the established block.
        essentials = plan.get("essentials")

    return {
        "plan": {**plan, "essentials": essentials},
        "essentials": essentials,
    }


def build_trip_branch() -> StateGraph:
    """Build the trip-plan branch: flights/hotels/weather in parallel, then itinerary."""
    branch = StateGraph(PlanBranchState, input_schema=PlanBranchInput)

    branch.add_node("flights", find_flights)
    branch.add_node("hotels", find_hotels)
    branch.add_node("weather", check_weather)
    branch.add_node("itinerary", plan_itinerary)

    branch.add_edge(START, "flights")
    branch.add_edge(START, "hotels")
    branch.add_edge(START, "weather")
    branch.add_edge("flights", "itinerary")
    branch.add_edge("hotels", "itinerary")
    branch.add_edge("weather", "itinerary")
    branch.add_edge("itinerary", END)

    return branch


def build_graph() -> StateGraph:
    """Build the uncompiled parent graph with dynamic conditional routing."""

    graph = StateGraph(TripState)

    # 1. Register all nodes
    graph.add_node("router", classify_intent)
    graph.add_node("planning_quota", enforce_planning_quota)
    graph.add_node("quick_reply", quick_reply)
    graph.add_node("advice", answer_question)
    graph.add_node("start_planning", start_planning)
    graph.add_node("trip_branch", build_trip_branch().compile())
    graph.add_node("essentials", research_essentials)
    graph.add_node("finalize", finalize_plan)

    # 2. START always activates the router first
    graph.add_edge(START, "router")

    # 3. Charge the planning quota only after intent is known, then route.
    graph.add_edge("router", "planning_quota")

    # 4. Route to a quick reply, advice, or the planning fan-out node.
    graph.add_conditional_edges(
        "planning_quota",
        choose_path,
        {
            "quick_reply": "quick_reply",
            "advice": "advice",
            "plan": "start_planning",
        },
    )

    # 5. Quick reply and advice finish directly at END
    graph.add_edge("quick_reply", END)
    graph.add_edge("advice", END)

    # 6. Planning starts both lanes in the same superstep:
    #    - trip_branch: flights/hotels/weather -> itinerary
    #    - essentials: runs for the whole duration of the trip_branch lane
    graph.add_edge("start_planning", "trip_branch")
    graph.add_edge("start_planning", "essentials")

    # 7. Join both lanes: the parent superstep waits for both tasks, then
    #    finalize attaches the essentials block to the finished plan.
    graph.add_edge("trip_branch", "finalize")
    graph.add_edge("essentials", "finalize")
    graph.add_edge("finalize", END)

    return graph


@lru_cache(maxsize=1)
def get_travel_graph():
    """Compile the graph with the active checkpointer."""
    return build_graph().compile(checkpointer=get_checkpointer())
