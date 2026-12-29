"""Tests for the generic Verdict eval protocol endpoints."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

import main
from src.eval_api import EvalRequest, extract_messages, run_eval, stream_eval_events


def _fake_result(turn: int, *, response_type: str = "plan") -> dict:
    return {
        "success": True,
        "thread_id": f"thread-{turn}",
        "response_type": response_type,
        "answer": f"Turn {turn} answer with enough detail.",
        "plan": {"itinerary_days": [{"day_number": 1}], "overview_summary": "Plan"},
        "destination": "Kyoto",
        "llm_calls": 3,
        "usage": {
            "model": "test-model",
            "prompt_tokens": 100 * turn,
            "completion_tokens": 20 * turn,
            "total_tokens": 120 * turn,
        },
    }


def _fake_stream_factory(calls: list[dict]):
    async def fake_stream(user_input: str, thread_id=None, user_id=None):
        calls.append({"message": user_input, "thread_id": thread_id, "user_id": user_id})
        index = len(calls)
        resolved_thread = thread_id or f"thread-{index}"
        yield {"event": "start", "thread_id": resolved_thread}
        yield {"event": "node_start", "node": "router"}
        yield {"event": "node_complete", "node": "router", "intent_type": "new_trip"}
        yield {"event": "node_start", "node": "itinerary"}
        yield {"event": "node_complete", "node": "itinerary"}
        result = _fake_result(index)
        result["thread_id"] = resolved_thread
        yield {"event": "complete", "result": result}

    return fake_stream


def test_extract_messages_supports_single_and_multi_turn() -> None:
    single = EvalRequest(input={"message": "Plan a trip to Kyoto"})
    assert extract_messages(single) == ["Plan a trip to Kyoto"]

    multi = EvalRequest(input={"message": "ignored", "turns": ["First", " Second "]})
    assert extract_messages(multi) == ["First", "Second"]

    with pytest.raises(ValueError):
        extract_messages(EvalRequest(input={"message": "   "}))


def test_require_eval_key_checks_configuration_and_header() -> None:
    with patch.object(main, "EVAL_API_KEY", "secret-key"):
        assert asyncio.run(main.require_eval_key(x_eval_key="secret-key")) is None
        with pytest.raises(HTTPException) as missing:
            asyncio.run(main.require_eval_key(x_eval_key=None))
        assert missing.value.status_code == 401
        with pytest.raises(HTTPException) as wrong:
            asyncio.run(main.require_eval_key(x_eval_key="nope"))
        assert wrong.value.status_code == 401

    with patch.object(main, "EVAL_API_KEY", ""):
        with pytest.raises(HTTPException) as unconfigured:
            asyncio.run(main.require_eval_key(x_eval_key="anything"))
        assert unconfigured.value.status_code == 503


def test_stream_eval_events_multi_turn_protocol() -> None:
    calls: list[dict] = []
    payload = EvalRequest(input={"turns": ["Plan a trip", "Add temples"]})

    async def collect():
        events = []
        async for event in stream_eval_events(
            payload,
            user_id="guest-1",
            stream_fn=_fake_stream_factory(calls),
        ):
            events.append(event)
        return events

    events = asyncio.run(collect())

    # Second turn reuses the thread id from the first turn, same guest.
    assert calls[0]["user_id"] == "guest-1"
    assert calls[0]["thread_id"] is None
    assert calls[1]["thread_id"] == "thread-1"
    assert calls[1]["message"] == "Add temples"

    node_events = [event for event in events if event["event"] in {"node_start", "node_complete"}]
    assert [event["turn"] for event in node_events] == [1, 1, 1, 1, 2, 2, 2, 2]
    assert all(isinstance(event["_elapsed_ms"], int) for event in node_events)

    complete = events[-1]
    assert complete["event"] == "complete"
    result = complete["result"]
    assert result["output"]["thread_id"] == "thread-1"
    metadata = result["metadata"]
    assert metadata["response_types"] == ["plan", "plan"]
    assert metadata["intents"] == ["new_trip", "new_trip"]
    assert metadata["turns"] == 2
    assert metadata["llm_calls"] == 6
    assert metadata["usage"]["prompt_tokens"] == 300
    assert metadata["usage"]["completion_tokens"] == 60
    assert metadata["thread_id"] == "thread-1"


def test_run_eval_builds_steps_for_non_stream_contract() -> None:
    calls: list[dict] = []
    payload = EvalRequest(input={"message": "Plan a trip to Kyoto"})

    async def run():
        return await run_eval(
            payload,
            user_id="guest-1",
            stream_fn=_fake_stream_factory(calls),
        )

    response = asyncio.run(run())

    assert response["output"]["response_type"] == "plan"
    assert [step["name"] for step in response["steps"]] == ["router", "itinerary"]
    assert response["steps"][0]["status"] == "ok"
    assert response["steps"][0]["metadata"]["intent_type"] == "new_trip"
    assert response["steps"][0]["started_at"] <= response["steps"][0]["finished_at"]
    assert response["tool_calls"] == []
    assert response["latency_ms"] >= 0
    assert response["metadata"]["intents"] == ["new_trip"]
    assert response["metadata"]["response_types"] == ["plan"]


def test_eval_endpoint_returns_json_and_sse_by_accept() -> None:
    calls: list[dict] = []
    payload = main.EvalRequest(input={"message": "Plan a trip to Kyoto"})

    with patch("main.create_guest_user", new=AsyncMock(return_value={"id": "guest-1"})), patch(
        "main.stream_travel_agent", new=_fake_stream_factory(calls)
    ):
        response = asyncio.run(
            main.eval_agent(payload, SimpleNamespace(headers={"accept": "application/json"}))
        )
        assert response["output"]["thread_id"] == "thread-1"
        assert response["steps"][0]["name"] == "router"
        assert calls[0]["user_id"] == "guest-1"

    calls.clear()
    with patch("main.create_guest_user", new=AsyncMock(return_value={"id": "guest-1"})), patch(
        "main.stream_travel_agent", new=_fake_stream_factory(calls)
    ):
        stream_response = asyncio.run(
            main.eval_agent(
                payload,
                SimpleNamespace(headers={"accept": "text/event-stream"}),
            )
        )

        async def collect():
            chunks = []
            async for chunk in stream_response.body_iterator:
                chunks.append(chunk)
            return chunks

        chunks = asyncio.run(collect())

    events = [
        json.loads(chunk.removeprefix("data: ").strip())
        for chunk in chunks
        if chunk.strip()
    ]
    kinds = [event["event"] for event in events]
    assert "node_start" in kinds and "node_complete" in kinds
    assert kinds[-1] == "complete"
    assert events[-1]["result"]["output"]["response_type"] == "plan"
    assert stream_response.media_type == "text/event-stream"


def test_eval_endpoint_rejects_empty_message_and_maps_errors() -> None:
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            main.eval_agent(
                main.EvalRequest(input={"message": ""}),
                SimpleNamespace(headers={"accept": "application/json"}),
            )
        )
    assert exc.value.status_code == 400

    async def failing_stream(**_kwargs):
        raise RuntimeError("provider returned 429")
        yield {}  # pragma: no cover

    with patch("main.create_guest_user", new=AsyncMock(return_value={"id": "guest-1"})), patch(
        "main.stream_travel_agent", new=failing_stream
    ):
        response = asyncio.run(
            main.eval_agent(
                main.EvalRequest(input={"message": "Plan a trip"}),
                SimpleNamespace(headers={"accept": "application/json"}),
            )
        )
        assert response.status_code == 429
        body = json.loads(response.body)
        assert body["success"] is False
        assert "AI rate limit" in body["error"]

    async def failing_stream_sse(**_kwargs):
        raise RuntimeError("boom")
        yield {}  # pragma: no cover

    with patch("main.create_guest_user", new=AsyncMock(return_value={"id": "guest-1"})), patch(
        "main.stream_travel_agent", new=failing_stream_sse
    ):
        stream_response = asyncio.run(
            main.eval_agent(
                main.EvalRequest(input={"message": "Plan a trip"}),
                SimpleNamespace(headers={"accept": "text/event-stream"}),
            )
        )

        async def first_chunk():
            async for chunk in stream_response.body_iterator:
                return chunk

        chunk = asyncio.run(first_chunk())

    error_event = json.loads(chunk.removeprefix("data: ").strip())
    assert error_event["event"] == "error"
    assert error_event["status_code"] == 500
    assert "boom" in error_event["error"]
