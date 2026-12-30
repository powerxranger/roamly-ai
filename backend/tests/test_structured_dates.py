"""Tests for structured ISO travel dates across router, weather, and TripPlan."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.router import classify_intent
from src.agents.weather import (
    _forecast_covers_window,
    _iso_date,
    check_weather,
)
from src.models.trip import Intent, Weather
from src.utils.plan_builder import build_trip_plan


class StructuredDateModelTests(unittest.TestCase):
    def test_intent_normalizes_iso_dates_and_drops_invalid_values(self):
        intent = Intent(
            travel_start_date=" 2026-12-20 ",
            travel_end_date="2026-12-25",
        )
        self.assertEqual(intent.travel_start_date, "2026-12-20")
        self.assertEqual(intent.travel_end_date, "2026-12-25")

        invalid = Intent(travel_start_date="Dec 20", travel_end_date="2026-13-01")
        self.assertIsNone(invalid.travel_start_date)
        self.assertIsNone(invalid.travel_end_date)

    def test_plan_builder_propagates_structured_dates(self):
        plan = build_trip_plan(
            destination="Lisbon",
            overview_summary="Five days in Lisbon.",
            travel_dates="Dec 20 to Dec 25, 2026",
            travel_start_date="2026-12-20",
            travel_end_date="2026-12-25",
        )
        self.assertEqual(plan["travel_start_date"], "2026-12-20")
        self.assertEqual(plan["travel_end_date"], "2026-12-25")
        self.assertEqual(plan["travel_dates"], "Dec 20 to Dec 25, 2026")


class RouterStructuredDateTests(unittest.TestCase):
    def _state(self, **overrides):
        state = {
            "query": "Plan a 5-day trip from New York to Lisbon, Dec 20 to 25, 2026",
            "messages": [],
            "destination": "",
            "origin": "",
            "travel_dates": None,
            "travel_start_date": None,
            "travel_end_date": None,
            "intent": None,
            "llm_calls": 0,
        }
        state.update(overrides)
        return state

    def _intent(self, **overrides):
        fields = {
            "intent_type": "new_trip",
            "destination": "Lisbon",
            "origin": "New York",
            "duration_days": 5,
            "travel_dates": "Dec 20 to 25, 2026",
            "travel_start_date": "2026-12-20",
            "travel_end_date": "2026-12-25",
            "timeline_precision": "exact",
            "needs_flights": True,
            "needs_hotels": True,
            "needs_weather": True,
            "needs_itinerary": True,
        }
        fields.update(overrides)
        return Intent(**fields)

    def test_router_prompt_includes_current_date_and_iso_date_instruction(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=self._intent())
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            asyncio.run(classify_intent(self._state()))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Current Date:", prompt)
        self.assertIn("travel_start_date / travel_end_date", prompt)
        self.assertIn("ISO dates", prompt)

    def test_router_returns_and_preserves_structured_dates(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=self._intent())
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(self._state()))
        self.assertEqual(result["travel_start_date"], "2026-12-20")
        self.assertEqual(result["travel_end_date"], "2026-12-25")

        follow_up = self._intent(
            intent_type="edit_itinerary",
            travel_dates=None,
            travel_start_date=None,
            travel_end_date=None,
            needs_flights=False,
            needs_hotels=False,
            needs_weather=False,
        )
        llm2 = MagicMock()
        llm2.ainvoke = AsyncMock(return_value=follow_up)
        with patch("src.agents.router.get_structured_llm", return_value=llm2):
            preserved = asyncio.run(
                classify_intent(
                    self._state(
                        query="Make Day 2 more relaxed",
                        travel_dates="Dec 20 to 25, 2026",
                        travel_start_date="2026-12-20",
                        travel_end_date="2026-12-25",
                        intent={"intent_type": "new_trip", "travel_start_date": "2026-12-20", "travel_end_date": "2026-12-25"},
                    )
                )
            )
        self.assertEqual(preserved["travel_start_date"], "2026-12-20")
        self.assertEqual(preserved["travel_end_date"], "2026-12-25")

    def test_router_clears_stale_iso_dates_when_timing_becomes_vague(self):
        vague = self._intent(
            travel_dates="in April",
            travel_start_date=None,
            travel_end_date=None,
            timeline_precision="month",
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=vague)
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(
                classify_intent(
                    self._state(
                        query="Move the trip to April",
                        travel_dates="Dec 20 to 25, 2026",
                        travel_start_date="2026-12-20",
                        travel_end_date="2026-12-25",
                    )
                )
            )
        self.assertEqual(result["travel_dates"], "in April")
        self.assertIsNone(result["travel_start_date"])
        self.assertIsNone(result["travel_end_date"])


class WeatherStructuredWindowTests(unittest.TestCase):
    def test_window_overlap_and_iso_normalization(self):
        self.assertEqual(_iso_date("2026-04-10"), "2026-04-10")
        self.assertIsNone(_iso_date("not-a-date"))
        self.assertIsNone(_iso_date(None))
        forecast = ["2026-04-10", "2026-04-11", "2026-04-12"]
        self.assertTrue(_forecast_covers_window("2026-04-10", "2026-04-12", forecast))
        self.assertFalse(_forecast_covers_window("2026-04-11", "2026-04-13", forecast))
        self.assertFalse(_forecast_covers_window("2026-04-09", "2026-04-10", forecast))
        self.assertFalse(_forecast_covers_window("2026-05-01", "2026-05-05", forecast))
        self.assertFalse(_forecast_covers_window("2026-04-11", "2026-04-12", []))

    def test_check_weather_prefers_structured_window_for_forecast(self):
        state = {
            "destination": "Lisbon",
            "travel_dates": "late spring",
            "travel_start_date": "2026-04-10",
            "travel_end_date": "2026-04-12",
            "intent": {
                "primary_city": "Lisbon",
                "needs_weather": True,
                "travel_dates": "late spring",
                "timeline_precision": "season",
                "travel_start_date": "2026-04-10",
                "travel_end_date": "2026-04-12",
            },
            "llm_calls": 0,
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-04-10",
                    "day": "Friday",
                    "temp_max": 20,
                    "temp_min": 11,
                    "weather": "Sunny",
                },
                {
                    "date": "2026-04-11",
                    "day": "Saturday",
                    "temp_max": 21,
                    "temp_min": 12,
                    "weather": "Sunny",
                },
                {
                    "date": "2026-04-12",
                    "day": "Sunday",
                    "temp_max": 19,
                    "temp_min": 10,
                    "weather": "Cloudy",
                },
            ]
        }
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Weather(
                timeline="x",
                current_conditions="Sunny",
                temperature="11°C - 20°C",
                forecast_summary="Sunny and mild.",
                packing_list=["Light layers"],
            )
        )
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="unused"),
        ) as seasonal_search, patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        seasonal_search.assert_not_awaited()
        self.assertEqual(result["weather_data"]["source"], "openweather")


    def test_wide_window_longer_than_forecast_uses_seasonal_guidance(self):
        state = {
            "destination": "Lisbon",
            "travel_dates": "April 10-20",
            "travel_start_date": "2026-04-10",
            "travel_end_date": "2026-04-20",
            "intent": {
                "primary_city": "Lisbon",
                "needs_weather": True,
                "travel_dates": "April 10-20",
                "timeline_precision": "exact",
                "travel_start_date": "2026-04-10",
                "travel_end_date": "2026-04-20",
            },
            "llm_calls": 0,
        }
        forecast = {
            "daily_forecast": [
                {"date": "2026-04-10", "temp_max": 20, "temp_min": 11, "weather": "Sunny"},
                {"date": "2026-04-11", "temp_max": 21, "temp_min": 12, "weather": "Sunny"},
                {"date": "2026-04-12", "temp_max": 19, "temp_min": 10, "weather": "Cloudy"},
            ]
        }
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Weather(
                timeline="x",
                current_conditions="Mild spring days",
                temperature="11C - 21C",
                forecast_summary="Typical April weather.",
                packing_list=["Light layers"],
            )
        )
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="Lisbon April averages: 11-21C, occasional showers."),
        ) as seasonal_search, patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        seasonal_search.assert_awaited_once()
        self.assertEqual(result["weather_data"]["source"], "live_search")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("SEASONAL CLIMATE GUIDANCE", prompt)
        self.assertNotIn("LIVE OpenWeather forecast", prompt)


if __name__ == "__main__":
    unittest.main()
