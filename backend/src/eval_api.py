"""Verdict evaluation protocol for Roamly.

These helpers wrap Roamly's existing planning pipeline (the same
``stream_travel_agent`` generator used by ``/api/travel/stream``) and expose it
through a transport-agnostic eval contract:

- ``run_eval`` returns one JSON payload:
  ``{output, steps, tool_calls, latency_ms, metadata}``.
- ``stream_eval_events`` yields SSE events (``node_start``, ``node_complete``,
  ``complete``) that Verdict's generic streaming agent consumes into trace
  steps and the final output.

Both functions support multi-turn tasks (``input.turns``) on a single Roamly
thread and create metadata the evaluation suite checks (``response_types``,
``intents``, ``usage``, ``llm_calls``).
"""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator, Callable
from typing import Any

from pydantic import BaseModel, Field

StreamFn = Callable[..., AsyncGenerator[dict[str, Any], None]]


class EvalRequest(BaseModel):
    """Generic Verdict task payload sent to the eval endpoint."""

    task_id: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)
    expected: Any = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    # Imported Verdict suite tasks may keep message/turns at the top level.
    message: str | None = None
    turns: list[Any] | None = None
    prompt: str | None = None


def extract_messages(payload: EvalRequest) -> list[str]:
    """Return the user message list from a Verdict task payload."""
    raw = payload.input or {}
    turns = raw.get("turns") if raw.get("turns") is not None else payload.turns
    if isinstance(turns, list) and turns:
        messages = [
            item.strip()
            for item in turns
            if isinstance(item, str) and item.strip()
        ]
    else:
        raw_message = raw.get("message") or raw.get("prompt")
        if raw_message is None:
            raw_message = payload.message or payload.prompt
        messages = [str(raw_message or "").strip()]
    if not messages or not any(messages):
        raise ValueError("Eval request needs input.message or input.turns.")
    return messages


def _merge_usage_dict(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, bool):
            target.setdefault(key, value)
        elif isinstance(value, (int, float)):
            target[key] = target.get(key, 0) + value
        elif isinstance(value, dict):
            bucket = target.setdefault(key, {})
            if isinstance(bucket, dict):
                _merge_usage_dict(bucket, value)
        else:
            target.setdefault(key, value)


def _sum_usage(usages: list[Any]) -> dict[str, Any] | None:
    """Aggregate per-turn usage dicts, summing numeric counters and by_node."""
    clean = [usage for usage in usages if isinstance(usage, dict)]
    if not clean:
        return None
    if len(clean) == 1:
        return dict(clean[0])
    totals: dict[str, Any] = {}
    models: list[str] = []
    for usage in clean:
        for key, value in usage.items():
            if key == "model":
                text = str(value or "").strip()
                for part in text.split(","):
                    name = part.strip()
                    if name and name not in models:
                        models.append(name)
            elif isinstance(value, dict):
                bucket = totals.setdefault(key, {})
                if isinstance(bucket, dict):
                    _merge_usage_dict(bucket, value)
            else:
                _merge_usage_dict(totals, {key: value})
    if models:
        totals["model"] = ", ".join(models)
    return totals


def _eval_metadata(
    *,
    result: dict[str, Any],
    response_types: list[Any],
    intents: list[Any],
    llm_calls: list[int],
    usages: list[Any],
    thread_id: str | None,
    turns: int,
) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "response_types": response_types,
        "intents": intents,
        "turns": turns,
        "thread_id": thread_id or result.get("thread_id"),
        "destination": result.get("destination"),
        "llm_calls": sum(llm_calls) if llm_calls else result.get("llm_calls"),
    }
    usage = _sum_usage(usages)
    if usage is not None:
        metadata["usage"] = usage
    return metadata


async def stream_eval_events(
    payload: EvalRequest,
    *,
    user_id: str,
    stream_fn: StreamFn,
) -> AsyncGenerator[dict[str, Any], None]:
    """Yield Verdict SSE events for all turns in ``payload``."""
    messages = extract_messages(payload)
    multi_turn = len(messages) > 1
    started = time.perf_counter()
    response_types: list[Any] = []
    intents: list[Any] = []
    llm_calls: list[int] = []
    usages: list[Any] = []
    thread_id: str | None = None
    final_result: dict[str, Any] | None = None

    for index, message in enumerate(messages, start=1):
        turn_result: dict[str, Any] | None = None
        turn_intent: Any = None
        async for event in stream_fn(
            user_input=message,
            thread_id=thread_id,
            user_id=user_id,
        ):
            kind = event.get("event")
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            if kind == "start":
                if event.get("thread_id"):
                    thread_id = str(event["thread_id"])
                continue
            if kind == "node_start":
                translated = {**event, "_elapsed_ms": elapsed_ms}
                if multi_turn:
                    translated["turn"] = index
                yield translated
                continue
            if kind == "node_complete":
                if event.get("node") == "router":
                    turn_intent = event.get("intent_type")
                translated = {**event, "_elapsed_ms": elapsed_ms}
                if multi_turn:
                    translated["turn"] = index
                yield translated
                continue
            if kind == "complete":
                raw_result = event.get("result")
                if isinstance(raw_result, dict):
                    turn_result = raw_result
                continue

        if turn_result is None:
            raise RuntimeError("Roamly returned no result for an eval turn.")

        response_types.append(turn_result.get("response_type"))
        intents.append(turn_intent)
        calls = turn_result.get("llm_calls")
        if isinstance(calls, (int, float)) and not isinstance(calls, bool):
            llm_calls.append(int(calls))
        if isinstance(turn_result.get("usage"), dict):
            usages.append(turn_result["usage"])
        if turn_result.get("thread_id"):
            thread_id = str(turn_result["thread_id"])
        final_result = turn_result

    if final_result is None:
        raise RuntimeError("Roamly returned no result.")

    latency_ms = int((time.perf_counter() - started) * 1000)
    metadata = _eval_metadata(
        result=final_result,
        response_types=response_types,
        intents=intents,
        llm_calls=llm_calls,
        usages=usages,
        thread_id=thread_id,
        turns=len(messages),
    )
    yield {
        "event": "complete",
        "result": {
            "output": final_result,
            "latency_ms": latency_ms,
            "metadata": metadata,
        },
    }


async def run_eval(
    payload: EvalRequest,
    *,
    user_id: str,
    stream_fn: StreamFn,
) -> dict[str, Any]:
    """Collect the eval stream into one generic JSON agent response."""
    steps: list[dict[str, Any]] = []
    starts: dict[str, list[float]] = {}
    final_payload: dict[str, Any] | None = None

    async for event in stream_eval_events(
        payload,
        user_id=user_id,
        stream_fn=stream_fn,
    ):
        kind = event.get("event")
        if kind == "node_start":
            node = str(event.get("node") or "node")
            raw_elapsed = event.get("_elapsed_ms")
            elapsed_ms = float(raw_elapsed) if isinstance(raw_elapsed, (int, float)) else 0.0
            starts.setdefault(node, []).append(elapsed_ms)
        elif kind == "node_complete":
            node = str(event.get("node") or "node")
            raw_elapsed = event.get("_elapsed_ms")
            elapsed_ms = float(raw_elapsed) if isinstance(raw_elapsed, (int, float)) else 0.0
            pending = starts.get(node) or []
            start_ms = pending.pop(0) if pending else None
            extra = {
                key: value
                for key, value in event.items()
                if key not in {"event", "node", "_elapsed_ms"}
            }
            extra["elapsed_ms"] = elapsed_ms
            step: dict[str, Any] = {
                "name": node,
                "status": "ok",
                "finished_at": round(elapsed_ms / 1000.0, 3),
                "metadata": extra,
            }
            if start_ms is not None:
                step["started_at"] = round(start_ms / 1000.0, 3)
            steps.append(step)
        elif kind == "complete":
            raw_payload = event.get("result")
            if isinstance(raw_payload, dict):
                final_payload = raw_payload

    if final_payload is None:
        raise RuntimeError("Eval stream ended without a complete event.")
    return {
        "output": final_payload.get("output"),
        "steps": steps,
        "tool_calls": [],
        "latency_ms": final_payload.get("latency_ms"),
        "metadata": final_payload.get("metadata") or {},
    }
