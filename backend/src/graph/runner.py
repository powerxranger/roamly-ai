"""Entry point the API layer calls to run one travel planning request."""

import uuid
from collections.abc import AsyncGenerator

from langchain_core.messages import HumanMessage

from src.config.settings import has_llm_key
from src.db.trips import save_trip_from_result
from src.graph.state import initial_state
from src.graph.workflow import get_travel_graph
from src.utils.llm_usage import UsageTracker


def _require_api_key():
    if not has_llm_key():
        raise ValueError(
            "No LLM API keys found. Please set DEEPSEEK_API_KEY or "
            "GEMINI_API_KEY in your .env file."
        )


# Channel names from before the vocabulary cleanup. Threads checkpointed back
# then still store these; the current schema hides them, so read the raw blob
# once when resuming.
LEGACY_CHANNELS = {
    "query": "user_query",
    "flights": "flight_results",
    "hotels": "hotel_results",
    "weather": "weather_results",
    "flight_data": "flight_model",
    "hotel_data": "hotel_model",
    "weather_data": "weather_model",
    "itinerary_days": "itinerary_model",
    "itinerary_text": "itinerary",
    "summary": "trip_summary",
    "history": "followup_history",
    # Pre-consolidation checkpoints stored essentials under a second channel.
    "essentials": "essentials_data",
}


def _merge_legacy_channels(values: dict, raw: dict) -> dict:
    """Copy pre-rename channel values onto their current names."""
    merged = dict(values)
    for key, legacy in LEGACY_CHANNELS.items():
        if key not in merged and legacy in raw:
            merged[key] = raw[legacy]
    return merged


async def _read_raw_channels(graph, config: dict) -> dict:
    """Read the checkpoint blob, where pre-rename channels are still stored."""
    checkpointer = getattr(graph, "checkpointer", None)
    if checkpointer is None:
        return {}
    try:
        saved = await checkpointer.aget_tuple(config)
    except Exception:
        return {}
    if saved is None:
        return {}
    return dict((saved.checkpoint or {}).get("channel_values") or {})


async def _load_existing_state(graph, config: dict) -> dict:
    """Return the thread state, including keys written before the rename.

    Read failures propagate instead of looking like a fresh thread: treating a
    transient failure as empty would bypass ownership checks and overwrite the
    owner's checkpoint.
    """
    try:
        snapshot = await graph.aget_state(config)
    except Exception as exc:
        raise RuntimeError("Could not load conversation state. Please try again.") from exc

    values = dict(snapshot.values) if snapshot and snapshot.values else {}
    if values.get("query"):
        return values

    merged = _merge_legacy_channels(values, await _read_raw_channels(graph, config))
    return merged if merged.get("query") else {}


def _build_input(
    user_input: str,
    existing_state: dict | None,
    user_id: str,
    *,
    enforce_quota: bool = True,
) -> dict:
    """Construct the graph input dictionary, preserving existing trip state on follow-ups."""
    if existing_state:
        existing_user = existing_state.get("user_id")

        # A thread id is not a secret. Refuse to load another profile's state,
        # including legacy checkpoints that never recorded an owner.
        if not existing_user or existing_user != user_id:
            raise PermissionError(
                "This conversation belongs to a different profile."
            )

        history = list(existing_state.get("history", []))
        history.append(user_input)

        return {
            "messages": [HumanMessage(content=user_input)],
            "query": user_input,
            "user_id": user_id,
            "destination": existing_state.get("destination", ""),
            "origin": existing_state.get("origin", ""),
            "travel_dates": existing_state.get("travel_dates"),
            "travel_start_date": existing_state.get("travel_start_date"),
            "travel_end_date": existing_state.get("travel_end_date"),
            # Trip context gathered on earlier turns must survive into the
            # router's merge step (duration, origin, budget, route cities...).
            "intent": existing_state.get("intent"),
            "flights": existing_state.get("flights", ""),
            "hotels": existing_state.get("hotels", ""),
            "weather": existing_state.get("weather", ""),
            "itinerary_text": existing_state.get("itinerary_text", ""),
            "flight_data": existing_state.get("flight_data"),
            "hotel_data": existing_state.get("hotel_data"),
            "itinerary_days": existing_state.get("itinerary_days"),
            "weather_data": existing_state.get("weather_data"),
            "summary": existing_state.get("summary", ""),
            "estimated_budget": existing_state.get("estimated_budget", ""),
            "recommendations": existing_state.get("recommendations", []),
            "followup_suggestions": existing_state.get("followup_suggestions", []),
            # Imagery is per-answer, never carried over from a previous turn.
            "image_query": None,
            "image_kind": "none",
            "essentials": existing_state.get("essentials"),
            "plan": existing_state.get("plan"),
            "history": history,
            "llm_calls": 0,
            "response_type": "plan",
            "answer_source": None,
            "skip_quota": not enforce_quota,
        }

    state = initial_state(user_input, user_id)
    state["skip_quota"] = not enforce_quota
    return state


def _build_response(thread_id: str, result: dict, run_llm_calls: int | None = None) -> dict:
    """Format the graph execution state into the API response dictionary."""
    response_type = result.get("response_type", "plan")
    plan = result.get("plan")
    if response_type != "conversation" and not isinstance(plan, dict):
        raise RuntimeError("The planner did not produce a plan for this request.")
    messages = result.get("messages") or []
    final_answer = messages[-1].content if messages else ""
    calls = run_llm_calls if run_llm_calls is not None else result.get("llm_calls", 0)

    if response_type == "conversation":
        suggestions = result.get("followup_suggestions") or []
    else:
        suggestions = (
            result.get("followup_suggestions")
            or (plan or {}).get("followup_suggestions", [])
        )

    return {
        "success": True,
        "thread_id": thread_id,
        "response_type": response_type,
        "query": result.get("query", ""),
        "answer": final_answer,
        "plan": None if response_type == "conversation" else plan,
        "destination": result.get("destination", ""),
        "flight_results": result.get("flights", ""),
        "itinerary": result.get("itinerary_text", ""),
        "followup_suggestions": suggestions,
        "image_query": result.get("image_query"),
        "image_kind": result.get("image_kind") or "none",
        "source": result.get("answer_source"),
        "llm_calls": calls,
    }


_STREAM_NODES = frozenset(
    {
        "router",
        "flights",
        "hotels",
        "weather",
        "essentials",
        "itinerary",
        "quick_reply",
        "advice",
    }
)


async def run_travel_agent(
    user_input: str,
    thread_id: str | None = None,
    user_id: str | None = None,
    *,
    persist: bool = True,
    enforce_quota: bool = True,
) -> dict:
    """Async entry point running graph nodes in parallel."""
    _require_api_key()

    if not user_id:
        raise PermissionError("A guest profile is required.")

    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    graph = get_travel_graph()

    existing_state = await _load_existing_state(graph, config)
    initial_llm_calls = existing_state.get("llm_calls", 0) if existing_state else 0

    input_data = _build_input(
        user_input, existing_state, user_id, enforce_quota=enforce_quota
    )
    usage_tracker = UsageTracker()

    result = await graph.ainvoke(
        input_data,
        config={**config, "callbacks": [usage_tracker]},
    )

    run_llm_calls = max(result.get("llm_calls", 0) - initial_llm_calls, 0)
    formatted = _build_response(thread_id, result, run_llm_calls=run_llm_calls)
    usage_tracker.attach(formatted)
    if persist:
        await save_trip_from_result(formatted, user_id)
    return formatted


async def stream_travel_agent(
    user_input: str,
    thread_id: str | None = None,
    user_id: str | None = None,
    *,
    persist: bool = True,
    enforce_quota: bool = True,
) -> AsyncGenerator[dict, None]:
    """Async generator yielding real-time execution events as nodes complete in LangGraph."""
    _require_api_key()

    if not user_id:
        raise PermissionError("A guest profile is required.")

    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    graph = get_travel_graph()

    existing_state = await _load_existing_state(graph, config)
    initial_llm_calls = existing_state.get("llm_calls", 0) if existing_state else 0
    has_existing_essentials = bool(
        existing_state.get("essentials")
        or (existing_state.get("plan") or {}).get("essentials")
    )

    input_data = _build_input(
        user_input, existing_state, user_id, enforce_quota=enforce_quota
    )

    yield {
        "event": "start",
        "thread_id": thread_id,
    }

    usage_tracker = UsageTracker()
    async for chunk in graph.astream(
        input_data,
        config={**config, "callbacks": [usage_tracker]},
        stream_mode=["updates", "debug"],
        subgraphs=True,
    ):
        if isinstance(chunk, tuple):
            if len(chunk) == 3:
                _namespace, mode, payload = chunk
            elif len(chunk) == 2:
                mode, payload = chunk
            else:
                continue
            if mode == "debug":
                if isinstance(payload, dict) and payload.get("type") == "task":
                    node_name = (payload.get("payload") or {}).get("name")
                    if node_name in _STREAM_NODES:
                        yield {"event": "node_start", "node": node_name}
                continue
            if mode != "updates":
                continue
        else:
            # Plain update chunks keep older mocked/custom graphs working.
            payload = chunk

        for node_name, node_update in payload.items():
            if node_name == "router":
                node_update = node_update or {}
                intent = node_update.get("intent") or {}
                intent_type = intent.get("intent_type", "new_trip")
                needs_itinerary = bool(intent.get("needs_itinerary", True))
                yield {
                    "event": "node_complete",
                    "node": "router",
                    "intent_type": intent_type,
                    "destination": node_update.get("destination", ""),
                    "origin": node_update.get("origin", ""),
                    # Same activation flags the research steps read, so clients
                    # can show the pipeline that will really run.
                    "needs_flights": bool(intent.get("needs_flights", True)),
                    "needs_hotels": bool(intent.get("needs_hotels", True)),
                    "needs_weather": bool(intent.get("needs_weather", True)),
                    "needs_itinerary": needs_itinerary,
                    # Essentials run for a fresh plan, or for a legacy edit
                    # that has no established block yet. Itinerary edits and
                    # component changes reuse the existing block.
                    "needs_essentials": bool(
                        intent.get(
                            "needs_essentials",
                            needs_itinerary
                            and (intent_type == "new_trip" or not has_existing_essentials),
                        )
                    ),
                }
            elif node_name in ("flights", "hotels", "weather", "essentials"):
                yield {
                    "event": "node_complete",
                    "node": node_name,
                }
            elif node_name in ("itinerary", "quick_reply", "advice"):
                yield {
                    "event": "node_complete",
                    "node": node_name,
                }

    final_snapshot = await graph.aget_state(config)
    final_values = final_snapshot.values if final_snapshot else {}
    run_llm_calls = max(final_values.get("llm_calls", 0) - initial_llm_calls, 0)
    formatted_result = _build_response(thread_id, final_values, run_llm_calls=run_llm_calls)
    usage_tracker.attach(formatted_result)
    if persist:
        await save_trip_from_result(formatted_result, user_id)

    yield {
        "event": "complete",
        "result": formatted_result,
    }
