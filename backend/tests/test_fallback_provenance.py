"""Regression tests for fallback behavior, provenance flags, and error mapping."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import main
from langchain_core.messages import AIMessage
from src.agents.advice import answer_question
from src.agents.flights import find_flights
from src.agents.hotels import _hotel_quality_issues, find_hotels
from src.agents.weather import _parse_weather_data
from src.graph.runner import _build_response
from src.models.trip import Advice, Hotel, HotelList, TransitInfo
from src.utils.rate_limit import RateLimitExceeded


class WeatherParserTests(unittest.TestCase):
    def test_accepts_forecast_dict_directly(self):
        forecast = {"daily_forecast": [{"date": "2026-04-01"}]}
        self.assertEqual(_parse_weather_data(forecast), forecast)

    def test_accepts_mcp_content_blocks_with_json_text(self):
        forecast = {"daily_forecast": [{"date": "2026-04-01"}]}
        raw = {"content": [{"type": "text", "text": json.dumps(forecast)}]}
        self.assertEqual(_parse_weather_data(raw), forecast)

    def test_accepts_tool_message_object(self):
        forecast = {"daily_forecast": [{"date": "2026-04-01"}]}

        class Message:
            content = [{"type": "text", "text": json.dumps(forecast)}]

        self.assertEqual(_parse_weather_data(Message()), forecast)

    def test_rejects_python_literals_and_invalid_json(self):
        self.assertEqual(_parse_weather_data("{'daily_forecast': []}"), {})
        self.assertEqual(_parse_weather_data("not json"), {})
        self.assertEqual(_parse_weather_data('[1, 2, 3]'), {})
        self.assertEqual(_parse_weather_data(None), {})


class FlightsProvenanceTests(unittest.TestCase):
    def _state(self):
        return {
            "destination": "Lisbon",
            "origin": "New York",
            "query": "Plan a trip to Lisbon",
            "intent": {"intent_type": "new_trip", "needs_flights": True},
        }

    def _llm(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=TransitInfo(
                origin="New York",
                destination="Lisbon",
                primary_mode="Flight",
                summary="Flights available.",
            )
        )
        return llm

    def test_search_failure_marks_model_knowledge(self):
        llm = self._llm()
        with patch(
            "src.agents.flights.tavily_mcp_search",
            new=AsyncMock(side_effect=RuntimeError("search down")),
        ), patch("src.agents.flights.get_structured_llm", return_value=llm):
            result = asyncio.run(find_flights(self._state()))

        self.assertEqual(result["flight_data"]["source"], "model_knowledge")
        self.assertIn("Model knowledge", result["flights"])
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("No live web search results were available", prompt)

    def test_search_results_mark_live_search(self):
        llm = self._llm()
        with patch(
            "src.agents.flights.tavily_mcp_search",
            new=AsyncMock(return_value="Live flight results"),
        ), patch("src.agents.flights.get_structured_llm", return_value=llm):
            result = asyncio.run(find_flights(self._state()))

        self.assertEqual(result["flight_data"]["source"], "live_search")
        self.assertIn("Live Web Search", result["flights"])


class HotelsProvenanceAndBudgetTests(unittest.TestCase):
    def _state(self, **intent_overrides):
        intent = {
            "intent_type": "new_trip",
            "needs_hotels": True,
            "duration_days": 5,
            "currency_code": "USD",
            "stay_style": "mid_range",
        }
        intent.update(intent_overrides)
        return {
            "destination": "Lisbon",
            "query": "Plan a trip to Lisbon",
            "intent": intent,
        }

    def _llm(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=HotelList(
                hotels=[
                    Hotel(
                        name="Affordable Inn",
                        tier="Recommended",
                        price_range="$90 - $130/night",
                    )
                ]
            )
        )
        return llm

    def test_empty_search_marks_model_knowledge(self):
        llm = self._llm()
        with patch(
            "src.agents.hotels.tavily_mcp_search",
            new=AsyncMock(return_value=[]),
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            result = asyncio.run(find_hotels(self._state()))

        self.assertEqual(result["hotel_data"][0]["source"], "model_knowledge")
        self.assertIn("Model knowledge", result["hotels"])
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("No live web search results were available", prompt)

    def test_quality_issues_flag_options_over_nightly_stay_cap(self):
        hotels = [
            Hotel(name="Pricey", tier="Recommended", price_range="$200 - $300/night"),
            Hotel(name="Fair", tier="Recommended", price_range="$100 - $140/night"),
            Hotel(name="Fair Two", tier="Boutique", price_range="$90 - $120/night"),
        ]
        issues = _hotel_quality_issues(
            hotels, stay_style="mid_range", total_nights=4, nightly_cap=150
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("exceed the affordable stay share", issues[0])
        self.assertIn("Pricey", issues[0])
        self.assertNotIn("Fair", issues[0])

    def test_equal_issue_retry_is_not_accepted(self):
        draft = HotelList(
            hotels=[
                Hotel(
                    name="Draft Luxury",
                    tier="Luxury",
                    price_range="$200 - $260/night",
                )
            ]
        )
        retry = HotelList(
            hotels=[
                Hotel(
                    name="Retry Luxury",
                    tier="Luxury",
                    price_range="$210 - $270/night",
                )
            ]
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[draft, retry])
        with patch(
            "src.agents.hotels.tavily_mcp_search",
            new=AsyncMock(return_value="context"),
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            result = asyncio.run(find_hotels(self._state(stay_style="mid_range")))

        self.assertEqual(result["hotel_data"][0]["name"], "Draft Luxury")


class AdviceProvenanceTests(unittest.TestCase):
    def _llm(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Advice(
                answer="Try the old-town market.",
                followup_suggestions=["Add a food walk"],
                image_query="Old town market",
                image_kind="market",
            )
        )
        return llm

    def test_search_failure_returns_model_knowledge_source(self):
        llm = self._llm()
        with patch(
            "src.agents.advice.tavily_mcp_search",
            new=AsyncMock(side_effect=RuntimeError("search down")),
        ), patch("src.agents.advice.get_structured_llm", return_value=llm):
            result = asyncio.run(
                answer_question({"destination": "Lisbon", "query": "Where to shop?"})
            )

        self.assertEqual(result["answer_source"], "model_knowledge")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("No live web search results were available", prompt)
        self.assertEqual(result["image_kind"], "market")

    def test_live_search_returns_live_search_source(self):
        llm = self._llm()
        with patch(
            "src.agents.advice.tavily_mcp_search",
            new=AsyncMock(return_value="Live Lisbon market guide"),
        ), patch("src.agents.advice.get_structured_llm", return_value=llm):
            result = asyncio.run(
                answer_question({"destination": "Lisbon", "query": "Where to shop?"})
            )

        self.assertEqual(result["answer_source"], "live_search")

    def test_runner_exposes_answer_source(self):
        response = _build_response(
            "thread-1",
            {
                "messages": [AIMessage(content="Done.")],
                "response_type": "conversation",
                "answer_source": "model_knowledge",
            },
        )
        self.assertEqual(response["source"], "model_knowledge")


class ProviderErrorMappingTests(unittest.TestCase):
    def test_rate_limit_errors_are_detected_without_false_substring_matches(self):
        status, details = main._travel_error_details(RuntimeError("provider returned 429"))
        self.assertEqual(status, 429)
        self.assertIn("AI rate limit temporarily reached", details["error"])

        status, details = main._travel_error_details(RuntimeError("request took 1429 ms"))
        self.assertEqual(status, 500)
        self.assertEqual(
            details["error"],
            "Something went wrong while preparing your plan. Please try again.",
        )
        self.assertNotIn("raw_error", details)

        class ServiceError(Exception):
            status_code = 413

        status, _details = main._travel_error_details(ServiceError("payload"))
        self.assertEqual(status, 429)

    def test_known_exception_types_map_consistently(self):
        status, details = main._travel_error_details(
            RateLimitExceeded("Too many plans.", 30)
        )
        self.assertEqual(status, 429)
        self.assertEqual(details["retry_after"], 30)

        status, details = main._travel_error_details(PermissionError("nope"))
        self.assertEqual(status, 403)
        self.assertEqual(details, {"error": "nope"})

        with patch("main.has_llm_key", return_value=False):
            status, details = main._travel_error_details(ValueError("No keys"))
        self.assertEqual(status, 428)
        self.assertEqual(details["missing"], ["DEEPSEEK_API_KEY or GEMINI_API_KEY"])

        with patch("main.has_llm_key", return_value=True):
            status, details = main._travel_error_details(ValueError("bad request"))
        self.assertEqual(status, 500)
        self.assertNotIn("missing", details)

    def test_stream_error_event_uses_shared_error_shape(self):
        async def failing_stream(**_kwargs):
            raise RuntimeError("provider returned 429")
            yield {}  # pragma: no cover

        with patch("main.stream_travel_agent", new=failing_stream):
            response = asyncio.run(
                main.travel_planner_stream(
                    main.TravelRequest(message="Plan a trip", thread_id="thread-1"),
                    user={"id": "guest-1"},
                )
            )
            chunks = []
            for _ in range(1):
                chunks.append(asyncio.run(response.body_iterator.__anext__()))

        payload = json.loads(chunks[0].removeprefix("data: ").strip())
        self.assertEqual(payload["event"], "error")
        self.assertEqual(payload["status_code"], 429)
        self.assertIn("AI rate limit temporarily reached", payload["error"])

    def test_non_stream_error_response_uses_shared_error_shape(self):
        with patch(
            "main.run_travel_agent",
            new=AsyncMock(side_effect=RuntimeError("provider returned 429")),
        ):
            response = asyncio.run(
                main.travel_planner(
                    main.TravelRequest(message="Plan a trip"),
                    user={"id": "guest-1"},
                )
            )

        self.assertEqual(response.status_code, 429)
        body = json.loads(response.body)
        self.assertFalse(body["success"])
        self.assertEqual(body["raw_error"], "provider returned 429")


if __name__ == "__main__":
    unittest.main()
