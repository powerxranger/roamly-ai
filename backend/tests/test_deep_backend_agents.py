"""Deep-audit regressions for backend agents, prompts, budget, and eval."""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

import main
from src.agents import router as router_agent
from src.agents import essentials as essentials_agent
from src.agents import weather as weather_agent
from src.agents import hotels as hotels_agent
from src.eval_api import EvalRequest, _sum_usage, extract_messages
from src.graph.runner import _build_response
from src.models.trip import (
    Advice,
    Essentials,
    Hotel,
    Intent,
    Itinerary,
    ItineraryDay,
    Weather,
)
from src.utils import budget, currency, logistics
from src.utils.plan_builder import build_trip_plan


class _StructuredLLM:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[str] = []

    async def ainvoke(self, messages):
        self.calls.append("\n".join(str(getattr(m, "content", "")) for m in messages))
        response = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        if isinstance(response, Exception):
            raise response
        return response


class EvalDeepTests(unittest.IsolatedAsyncioTestCase):
    async def test_multi_turn_eval_keeps_thread_until_request_finishes(self):
        deleted: list[str] = []
        states: dict[str, dict] = {}
        calls: list[dict] = []

        class FakeSaver:
            async def adelete_thread(self, thread_id):
                deleted.append(thread_id)
                states.pop(thread_id, None)

        async def fake_stream(
            user_input,
            thread_id=None,
            user_id=None,
            persist=True,
            enforce_quota=True,
        ):
            calls.append(
                {
                    "message": user_input,
                    "thread_id": thread_id,
                    "persist": persist,
                    "enforce_quota": enforce_quota,
                }
            )
            resolved = thread_id or "thread-eval"
            if resolved in deleted:
                raise AssertionError("Checkpoint was deleted between eval turns")
            state = states.setdefault(resolved, {"turns": []})
            state["turns"].append(user_input)
            yield {"event": "start", "thread_id": resolved}
            yield {"event": "node_complete", "node": "router", "intent_type": "new_trip"}
            result = {
                "success": True,
                "thread_id": resolved,
                "response_type": "plan",
                "answer": f"turn {len(state['turns'])}",
                "plan": {"destination_title": "Kyoto", "overview_summary": "Plan"},
                "destination": "Kyoto",
                "llm_calls": 1,
            }
            yield {"event": "complete", "result": result}

        payload = EvalRequest(input={"turns": ["Plan Kyoto", "Add temples"]})
        with patch("main.stream_travel_agent", new=fake_stream), patch(
            "main.get_checkpointer", return_value=FakeSaver()
        ):
            result = await main.eval_agent(
                payload, SimpleNamespace(headers={"accept": "application/json"})
            )

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["thread_id"], None)
        self.assertEqual(calls[1]["thread_id"], "thread-eval")
        self.assertFalse(calls[0]["persist"])
        self.assertFalse(calls[0]["enforce_quota"])
        self.assertEqual(result["metadata"]["response_types"], ["plan", "plan"])
        self.assertEqual(deleted, ["thread-eval"])

    async def test_eval_rejects_too_many_turns_and_long_messages(self):
        payload = EvalRequest(input={"turns": ["a"] * (main.EVAL_MAX_TURNS + 1)})
        with patch.object(main, "RATE_LIMIT_ENABLED", False):
            with self.assertRaises(HTTPException) as too_many:
                await main.eval_agent(
                    payload, SimpleNamespace(headers={"accept": "application/json"})
                )
        self.assertEqual(too_many.exception.status_code, 400)

        long_payload = EvalRequest(
            input={"message": "x" * (main.EVAL_MAX_MESSAGE_CHARS + 1)}
        )
        with patch.object(main, "RATE_LIMIT_ENABLED", False):
            with self.assertRaises(HTTPException) as too_long:
                await main.eval_agent(
                    long_payload, SimpleNamespace(headers={"accept": "application/json"})
                )
        self.assertEqual(too_long.exception.status_code, 400)

    def test_eval_extract_accepts_top_level_suite_fields(self):
        self.assertEqual(
            extract_messages(EvalRequest(message="Plan Kyoto")), ["Plan Kyoto"]
        )
        self.assertEqual(
            extract_messages(EvalRequest(turns=["Plan Kyoto", "Add temples"])),
            ["Plan Kyoto", "Add temples"],
        )

    def test_eval_usage_sums_nested_by_node_and_models(self):
        usage = _sum_usage(
            [
                {
                    "prompt_tokens": 10,
                    "by_node": {"router": {"prompt_tokens": 4}},
                    "model": "model-a",
                },
                {
                    "prompt_tokens": 20,
                    "by_node": {"router": {"prompt_tokens": 6}, "hotels": {"prompt_tokens": 8}},
                    "model": "model-b",
                },
            ]
        )
        self.assertEqual(usage["prompt_tokens"], 30)
        self.assertEqual(usage["by_node"]["router"]["prompt_tokens"], 10)
        self.assertEqual(usage["by_node"]["hotels"]["prompt_tokens"], 8)
        self.assertEqual(usage["model"], "model-a, model-b")


class RouterDeepTests(unittest.IsolatedAsyncioTestCase):
    async def _classify(self, intent: Intent, state: dict) -> dict:
        llm = _StructuredLLM(intent)
        with patch.object(router_agent, "get_structured_llm", return_value=llm):
            return await router_agent.classify_intent(state)

    async def test_new_destination_trip_clears_previous_trip_context(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Tokyo",
            origin="London",
            arrival_city="Tokyo",
            return_city="Tokyo",
            primary_city="Tokyo",
            duration_days=10,
            currency_code="JPY",
            stay_style="luxury",
            traveler_count=4,
            budget_amount=500000,
            budget_scope="total",
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        state = {
            "query": "Plan a 10-day trip from London to Tokyo",
            "messages": [],
            "destination": "Paris",
            "origin": "New York",
            "travel_dates": "April",
            "flights": "Paris flight",
            "hotels": "Paris hotel",
            "weather": "Paris weather",
            "itinerary_text": "Day 1 Paris",
            "flight_data": {"destination": "Paris"},
            "hotel_data": [{"name": "Paris Stay"}],
            "weather_data": {"temperature": "15C"},
            "itinerary_days": [{"day_number": 1, "title": "Eiffel"}],
            "plan": {"destination_title": "Paris", "overview_summary": "Paris"},
            "summary": "Paris summary",
            "estimated_budget": "$2,800",
            "recommendations": ["Old recommendation"],
            "followup_suggestions": ["Old followup"],
            "essentials": {"country_code": "FR"},
            "intent": {
                "intent_type": "new_trip",
                "currency_code": "USD",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 2800.0,
                "budget_scope": "total",
                "arrival_city": "Paris",
                "return_city": "Paris",
                "primary_city": "Paris",
                "duration_days": 5,
                "timeline_precision": "month",
            },
        }

        result = await self._classify(intent, state)

        self.assertEqual(result["intent"]["currency_code"], "JPY")
        self.assertEqual(result["intent"]["stay_style"], "luxury")
        self.assertEqual(result["intent"]["traveler_count"], 4)
        self.assertEqual(result["intent"]["budget_amount"], 500000)
        self.assertEqual(result["destination"], "Tokyo")
        self.assertIsNone(result["travel_dates"])
        self.assertIsNone(result["plan"])
        self.assertIsNone(result["flight_data"])
        self.assertEqual(result["itinerary_text"], "")
        self.assertIsNone(result["essentials"])

    async def test_rephrased_destination_preserves_route_and_dates(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Tokyo & Kyoto",
            origin="Delhi",
            arrival_city="Tokyo",
            return_city="Kyoto",
            duration_days=7,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        state = {
            "query": "We fly from Delhi",
            "messages": [],
            "destination": "Tokyo and Kyoto, Japan",
            "origin": "Delhi",
            "travel_dates": "late spring",
            "intent": {
                "currency_code": "INR",
                "arrival_city": "Tokyo",
                "return_city": "Kyoto",
                "primary_city": "Tokyo",
                "duration_days": 7,
                "timeline_precision": "season",
            },
        }
        result = await self._classify(intent, state)
        self.assertEqual(result["travel_dates"], "late spring")
        self.assertEqual(result["intent"]["timeline_precision"], "season")
        self.assertEqual(result["intent"]["currency_code"], "INR")

    async def test_activation_flags_are_enforced_from_intent_type(self):
        cheap = Intent(
            intent_type="change_hotels",
            destination="Rome",
            origin="London",
            duration_days=3,
            needs_hotels=False,
            needs_itinerary=False,
            needs_flights=False,
        )
        state = {
            "query": "Switch to boutique stays in Trastevere",
            "messages": [],
            "destination": "Rome",
            "origin": "London",
            "itinerary_text": "Day 1",
            "hotels": "old hotels",
        }
        result = await self._classify(cheap, state)
        self.assertTrue(result["intent"]["needs_hotels"])
        self.assertTrue(result["intent"]["needs_itinerary"])
        self.assertFalse(result["intent"]["needs_flights"])
        self.assertFalse(result["intent"]["needs_weather"])

        details = Intent(intent_type="needs_details", destination="Rome")
        details_result = await self._classify(details, {"query": "Trip to Rome", "messages": []})
        self.assertFalse(details_result["intent"]["needs_itinerary"])
        self.assertFalse(details_result["intent"]["needs_flights"])

    async def test_timing_or_duration_edit_refreshes_weather_and_hotels(self):
        intent = Intent(
            intent_type="edit_itinerary",
            destination="Paris",
            origin="London",
            duration_days=7,
            needs_itinerary=True,
            needs_weather=False,
            needs_hotels=False,
        )
        state = {
            "query": "Extend the trip to 7 days",
            "messages": [],
            "destination": "Paris",
            "origin": "London",
            "itinerary_text": "Day 1",
            "intent": {"duration_days": 4, "currency_code": "EUR"},
        }
        result = await self._classify(intent, state)
        self.assertTrue(result["intent"]["needs_weather"])
        self.assertTrue(result["intent"]["needs_hotels"])
        self.assertTrue(result["intent"]["needs_itinerary"])


class ModelValidationTests(unittest.TestCase):
    def test_intent_dates_duration_and_flags_are_normalized(self):
        self.assertIsNone(Intent(duration_days=-3).duration_days)
        self.assertEqual(Intent(timeline_precision="Exact").timeline_precision, "exact")
        self.assertEqual(Intent(timeline_precision="exact_date").timeline_precision, "exact")
        self.assertEqual(Intent(timeline_precision="nonsense").timeline_precision, "unspecified")
        intent = Intent(
            travel_start_date="2027-05-10",
            duration_days=5,
            needs_flights=None,
        )
        self.assertEqual(intent.travel_end_date, "2027-05-14")
        self.assertFalse(intent.needs_flights)

        reversed_range = Intent(
            travel_start_date="2027-05-15", travel_end_date="2027-05-10"
        )
        self.assertEqual(reversed_range.travel_start_date, "2027-05-10")
        self.assertEqual(reversed_range.travel_end_date, "2027-05-15")
        self.assertEqual(reversed_range.duration_days, 6)

    def test_essentials_country_code_and_advice_validation(self):
        self.assertEqual(Essentials(country_code="Japan").country_code, "")
        self.assertEqual(Essentials(country_code="jp").country_code, "JP")
        with self.assertRaises(ValidationError):
            Advice(answer="   ")


class BudgetDeepTests(unittest.TestCase):
    def test_per_person_stays_are_divided_across_travelers(self):
        hotels = [{"name": "Stay", "price_range": "$180 - $220/night"}]
        total = budget.budget_total(
            [{"category": "stays", "label": "stays", "amount": 800}],
            hotel_data=hotels,
            total_nights=4,
            selected_stay="Stay",
            budget_scope="per_person",
            traveler_count=2,
        )
        self.assertEqual(total, 400.0)  # 4 nights x $200 / 2 travelers
        text = budget.format_budget(
            [{"category": "stays", "label": "stays", "amount": 800}],
            hotel_data=hotels,
            total_nights=4,
            selected_stay="Stay",
            budget_scope="per_person",
            traveler_count=2,
            currency="USD",
        )
        self.assertTrue(text.startswith("Per person:"))

    def test_selected_hotel_requires_exact_name(self):
        hotels = [
            {"name": "Grand", "price_range": "$50"},
            {"name": "Grand Plaza", "price_range": "$300"},
        ]
        total = budget.budget_total(
            [{"category": "stays", "label": "stays", "amount": 100}],
            hotel_data=hotels,
            total_nights=2,
            selected_stay="Grand Plaza",
        )
        self.assertEqual(total, 600.0)

    def test_mixed_or_missing_multi_city_nights_do_not_partially_underprice(self):
        # Incomplete stay data keeps the model's own stays line rather than
        # silently pricing only one city.
        self.assertEqual(
            budget.budget_total(
                [{"category": "stays", "label": "stays", "amount": 100}],
                hotel_data=[
                    {"name": "A", "city": "A", "nights": 2, "price_range": "$100"},
                    {"name": "B", "city": "B", "nights": None, "price_range": "$100"},
                ],
                total_nights=4,
            ),
            100.0,
        )
        self.assertEqual(
            budget.budget_total(
                [{"category": "stays", "label": "stays", "amount": 100}],
                hotel_data=[
                    {"name": "A", "city": "A", "nights": None, "price_range": "$100"},
                    {"name": "B", "city": "B", "nights": None, "price_range": "$100"},
                ],
                total_nights=4,
            ),
            100.0,
        )

    def test_unlabeled_budget_total_gets_currency_marker(self):
        normalized = currency.normalize_budget_currency(
            "Total for 2: 2600 = flights 1150 + stays 900", "USD"
        )
        self.assertEqual(
            normalized, "Total for 2: $2600 = flights $1150 + stays $900"
        )


class ItineraryDeepTests(unittest.TestCase):
    def test_wrong_day_count_retries_then_succeeds(self):
        wrong = Itinerary(
            destination="Kyoto",
            summary="Short plan.",
            days=[ItineraryDay(day_number=1, title="Day 1")],
        )
        fixed = Itinerary(
            destination="Kyoto",
            summary="Full plan.",
            days=[
                ItineraryDay(day_number=1, title="Day 1"),
                ItineraryDay(day_number=2, title="Day 2"),
                ItineraryDay(day_number=3, title="Day 3"),
            ],
        )
        llm = _StructuredLLM(wrong, fixed)
        state = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "intent": {
                "intent_type": "new_trip",
                "needs_itinerary": True,
                "duration_days": 3,
                "currency_code": "JPY",
            },
        }
        from src.agents.itinerary import plan_itinerary

        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))
        self.assertEqual(len(result["itinerary_days"]), 3)
        self.assertEqual(result["llm_calls"], 2)

    def test_empty_itinerary_raises_after_retry(self):
        empty = Itinerary(destination="Kyoto", summary="Empty.", days=[])
        llm = _StructuredLLM(empty, empty)
        state = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "intent": {
                "intent_type": "new_trip",
                "needs_itinerary": True,
                "duration_days": 2,
            },
        }
        from src.agents.itinerary import plan_itinerary

        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            with self.assertRaises(RuntimeError):
                asyncio.run(plan_itinerary(state))


class WeatherDeepTests(unittest.TestCase):
    def test_forecast_is_filtered_to_trip_window_and_zero_c_is_kept(self):
        forecast = {
            "daily_forecast": [
                {"date": "2026-12-29", "temp_max": 5, "temp_min": 1, "weather": "Rain"},
                {"date": "2027-01-01", "temp_max": 0.0, "temperature": 20.0, "temp_min": -2, "weather": "Snow"},
                {"date": "2027-01-02", "temp_max": 2, "temp_min": -1, "weather": "Clear"},
            ]
        }
        llm = _StructuredLLM(
            Weather(
                current_conditions="Cold",
                temperature="-2C - 2C",
                forecast_summary="Cold and clear.",
                packing_list=["Warm coat"],
            )
        )
        state = {
            "destination": "Kyoto",
            "intent": {
                "intent_type": "new_trip",
                "needs_weather": True,
                "primary_city": "Kyoto",
                "travel_start_date": "2027-01-01",
                "travel_end_date": "2027-01-02",
                "timeline_precision": "exact",
            },
        }
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ) as forecast_call, patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ), patch("src.agents.weather.tavily_mcp_search", new=AsyncMock()) as search_call:
            asyncio.run(weather_agent.check_weather(state))

        forecast_call.assert_awaited_once()
        search_call.assert_not_awaited()
        prompt = llm.calls[0]
        self.assertNotIn("2026-12-29", prompt)
        self.assertIn("2027-01-01", prompt)
        self.assertIn("2027-01-02", prompt)
        self.assertIn("Daytime: 0.0°C", prompt)
        self.assertNotIn("Daytime: 20.0°C", prompt)

    def test_fallback_weather_label_matches_existing_source(self):
        existing = {
            "timeline": "April",
            "current_conditions": "Mild",
            "temperature": "15C",
            "forecast_summary": "Mild spring.",
            "packing_list": ["Jacket"],
            "source": "openweather",
        }
        state = {
            "destination": "Lisbon",
            "weather": "Existing weather text",
            "weather_data": existing,
            "intent": {
                "intent_type": "edit_itinerary",
                "needs_weather": True,
                "primary_city": "Lisbon",
            },
        }
        # Edit intents raise instead of silently showing mismatched provenance.
        with patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="Mild climate"),
        ), patch(
            "src.agents.weather.get_structured_llm",
            return_value=_StructuredLLM(RuntimeError("LLM down")),
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(weather_agent.check_weather(state))


class HotelAndEssentialsDeepTests(unittest.TestCase):
    def test_hotel_quality_flags_empty_list_and_bad_multi_city_route(self):
        self.assertTrue(
            hotels_agent._hotel_quality_issues(
                [], stay_style="mid_range", total_nights=4
            )
        )
        hotels = [
            Hotel(name="City A", tier="Boutique", city="A", nights=None),
            Hotel(name="City B", tier="Boutique", city="B", nights=None),
        ]
        issues = hotels_agent._hotel_quality_issues(
            hotels,
            stay_style="mid_range",
            total_nights=4,
            multi_city=True,
            arrival_city="A",
            return_city="C",
        )
        self.assertTrue(any("needs a city and nights count" in issue for issue in issues))
        self.assertTrue(any("final stay must be in the return city" in issue for issue in issues))

    def test_emergency_numbers_require_whole_digit_boundary(self):
        contacts = [
            SimpleNamespace(number="110", label="Police"),
            SimpleNamespace(number="112", label="Emergency"),
        ]
        grounded = essentials_agent._ground_emergency_contacts(
            contacts, "Dial 1120 for a serial number; call 110 for police."
        )
        self.assertEqual([c.number for c in grounded], ["110"])

    def test_essentials_marks_model_knowledge_when_search_fails(self):
        llm = _StructuredLLM(
            Essentials(
                country_code="JP",
                phrases=[{"local": "こんにちは", "english": "Hello"}],
                etiquette=["Bow gently."],
                souvenirs=[{"item": "Tenugui"}],
                safety=["Keep cash safe."],
                cash={"currency": "JPY"},
                connectivity={"sim_and_esim": "eSIM works"},
                emergency=[{"label": "Police", "number": "110"}],
            )
        )
        with patch(
            "src.agents.essentials.tavily_mcp_search",
            new=AsyncMock(return_value=""),
        ), patch(
            "src.agents.essentials.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(
                essentials_agent.research_essentials(
                    {
                        "destination": "Kyoto",
                        "origin": "Delhi",
                        "intent": {"intent_type": "new_trip", "needs_itinerary": True},
                    }
                )
            )
        essentials = result["essentials"]
        self.assertEqual(essentials["source"], "model_knowledge")
        self.assertEqual(essentials["emergency"], [])


class LogicAndRunnerDeepTests(unittest.TestCase):
    def test_one_way_intent_coercion_and_plan_propagation(self):
        self.assertFalse(Intent(intent_type="new_trip").one_way)
        self.assertTrue(Intent(intent_type="new_trip", one_way="true").one_way)
        self.assertTrue(
            Intent(intent_type="new_trip", one_way=1, destination="Goa").one_way
        )
        plan = build_trip_plan(
            destination="Goa",
            overview_summary="One-way trip to Goa.",
            one_way=True,
        )
        self.assertTrue(plan["one_way"])
        self.assertFalse(
            build_trip_plan(destination="Goa", overview_summary="Round trip.")[
                "one_way"
            ]
        )

    def test_city_matching_avoids_substring_false_positives(self):
        self.assertFalse(
            logistics.hotel_matches_city({"location": "Venice, Italy"}, "Nice")
        )
        self.assertFalse(
            logistics.hotel_matches_city({"city": "New York"}, "York")
        )
        self.assertTrue(
            logistics.hotel_matches_city({"location": "Trastevere, Rome"}, "Rome")
        )

    def test_conversation_response_clears_stale_plan_and_suggestions(self):
        result = _build_response(
            "thread-1",
            {
                "response_type": "conversation",
                "messages": [SimpleNamespace(content="Here is advice.")],
                "plan": {
                    "destination_title": "Kyoto",
                    "followup_suggestions": ["Old suggestion"],
                },
                "followup_suggestions": [],
            },
        )
        self.assertIsNone(result["plan"])
        self.assertEqual(result["followup_suggestions"], [])

    def test_plan_response_without_plan_raises(self):
        with self.assertRaises(RuntimeError):
            _build_response(
                "thread-1",
                {
                    "response_type": "plan",
                    "messages": [SimpleNamespace(content="No plan")],
                    "plan": None,
                },
            )


if __name__ == "__main__":
    unittest.main()
