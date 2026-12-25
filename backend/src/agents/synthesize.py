"""Runs itinerary synthesis and essentials research concurrently."""

from __future__ import annotations

import asyncio

from src.agents.essentials import research_essentials
from src.agents.itinerary import plan_itinerary
from src.graph.state import TripState


async def synthesize_plan(state: TripState) -> dict:
    """Synthesize the itinerary while researching destination essentials.

    Itinerary synthesis only needs flights, hotels, and weather; essentials
    are attached to the finished plan. Running both inside one graph node lets
    the slower of the two overlap the other instead of blocking a LangGraph
    superstep barrier and then running sequentially.
    """
    itinerary_result, essentials_result = await asyncio.gather(
        plan_itinerary(state),
        research_essentials(state),
    )
    result = dict(itinerary_result or {})
    essentials_result = essentials_result or {}

    # Keep the itinerary answer as the final assistant message so the API
    # returns the trip summary rather than the essentials status note.
    messages = list(essentials_result.get("messages") or []) + list(
        result.get("messages") or []
    )
    if messages:
        result["messages"] = messages

    itinerary_calls = int(result.get("llm_calls") or 0)
    essentials_calls = int(essentials_result.get("llm_calls") or 0)
    if "llm_calls" in result or "llm_calls" in essentials_result:
        result["llm_calls"] = itinerary_calls + essentials_calls

    if "essentials_data" in essentials_result:
        essentials = essentials_result["essentials_data"]
        result["essentials_data"] = essentials
        if result.get("plan"):
            result["plan"] = {**result["plan"], "essentials": essentials}
            result["essentials"] = essentials
    elif result.get("plan"):
        result["essentials"] = result["plan"].get("essentials")

    return result
