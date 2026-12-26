"""New-trip failures must not silently reuse a prior destination's sections."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.flights import find_flights
from src.agents.hotels import find_hotels
from src.agents.itinerary import plan_itinerary
from src.agents.weather import check_weather


def _failing_llm():
    llm = MagicMock()
    llm.ainvoke = AsyncMock(side_effect=RuntimeError("LLM unavailable"))
    return llm


class NewTripFailureReuseTests(unittest.TestCase):
    def test_flights_does_not_reuse_prior_data_on_new_trip_failure(self):
        state = {
            "destination": "Lisbon",
            "origin": "New York",
            "query": "Plan a trip to Lisbon",
            "flight_data": {"origin": "Rome", "destination": "Milan"},
            "intent": {"intent_type": "new_trip", "needs_flights": True},
        }
        with patch(
            "src.agents.flights.tavily_mcp_search", new=AsyncMock(return_value="ctx")
        ), patch(
            "src.agents.flights.get_structured_llm", return_value=_failing_llm()
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(find_flights(state))

    def test_flights_preserves_prior_data_on_transit_change_failure(self):
        existing = {"origin": "Rome", "destination": "Milan"}
        state = {
            "destination": "Lisbon",
            "origin": "New York",
            "query": "Find cheaper flights",
            "flight_data": existing,
            "intent": {"intent_type": "change_transit", "needs_flights": True},
        }
        with patch(
            "src.agents.flights.tavily_mcp_search", new=AsyncMock(return_value="ctx")
        ), patch(
            "src.agents.flights.get_structured_llm", return_value=_failing_llm()
        ):
            result = asyncio.run(find_flights(state))
        self.assertEqual(result["flight_data"]["origin"], "Rome")

    def test_hotels_does_not_reuse_prior_data_on_new_trip_failure(self):
        state = {
            "destination": "Lisbon",
            "query": "Plan a trip to Lisbon",
            "hotel_data": [
                {"name": "Old Hotel", "tier": "Luxury", "description": "Prior stay"}
            ],
            "intent": {"intent_type": "new_trip", "needs_hotels": True},
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search", new=AsyncMock(return_value="ctx")
        ), patch(
            "src.agents.hotels.get_structured_llm", return_value=_failing_llm()
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(find_hotels(state))

    def test_hotels_preserves_prior_data_on_hotel_change_failure(self):
        state = {
            "destination": "Lisbon",
            "query": "Switch to boutique stays",
            "hotel_data": [
                {"name": "Old Hotel", "tier": "Luxury", "description": "Prior stay"}
            ],
            "intent": {"intent_type": "change_hotels", "needs_hotels": True},
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search", new=AsyncMock(return_value="ctx")
        ), patch(
            "src.agents.hotels.get_structured_llm", return_value=_failing_llm()
        ):
            result = asyncio.run(find_hotels(state))
        self.assertEqual(result["hotel_data"][0]["name"], "Old Hotel")

    def test_weather_does_not_reuse_prior_data_on_new_trip_llm_failure(self):
        state = {
            "destination": "Lisbon",
            "query": "Plan a trip to Lisbon",
            "weather_data": {"temperature": "10°C", "forecast_summary": "Prior city"},
            "intent": {"intent_type": "new_trip", "needs_weather": True},
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-04-01",
                    "day": "Wednesday",
                    "temp_max": 18,
                    "temp_min": 10,
                    "weather": "Clear",
                }
            ]
        }
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="Mild climate year-round."),
        ), patch(
            "src.agents.weather.get_structured_llm", return_value=_failing_llm()
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(check_weather(state))

    def test_weather_preserves_prior_data_on_edit_failure(self):
        state = {
            "destination": "Lisbon",
            "query": "Make Day 2 relaxed",
            "weather_data": {"temperature": "10°C", "forecast_summary": "Prior city"},
            "intent": {"intent_type": "edit_itinerary", "needs_weather": True},
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-04-01",
                    "day": "Wednesday",
                    "temp_max": 18,
                    "temp_min": 10,
                    "weather": "Clear",
                }
            ]
        }
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="Mild climate year-round."),
        ), patch(
            "src.agents.weather.get_structured_llm", return_value=_failing_llm()
        ):
            result = asyncio.run(check_weather(state))
        self.assertEqual(result["weather_data"]["temperature"], "10°C")

    def test_weather_does_not_reuse_prior_data_when_all_sources_fail_on_new_trip(self):
        state = {
            "destination": "Lisbon",
            "query": "Plan a trip to Lisbon",
            "weather_data": {"temperature": "10°C", "forecast_summary": "Prior city"},
            "intent": {"intent_type": "new_trip", "needs_weather": True},
        }
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(side_effect=RuntimeError("weather down")),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(side_effect=RuntimeError("search down")),
        ), patch(
            "src.agents.weather.get_structured_llm", return_value=_failing_llm()
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(check_weather(state))

    def test_itinerary_does_not_reuse_prior_days_on_new_trip_failure(self):
        state = {
            "destination": "Lisbon",
            "origin": "New York",
            "query": "Plan a trip to Lisbon",
            "itinerary_days": [
                {"day_number": 1, "title": "Old Rome day", "morning": "Colosseum"}
            ],
            "plan": {"destination_title": "Rome", "overview_summary": "Old Rome plan"},
            "intent": {
                "intent_type": "new_trip",
                "needs_itinerary": True,
                "duration_days": 3,
            },
        }
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=_failing_llm()
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(plan_itinerary(state))

    def test_itinerary_preserves_prior_days_on_edit_failure(self):
        existing_days = [
            {"day_number": 1, "title": "Old Rome day", "morning": "Colosseum"}
        ]
        state = {
            "destination": "Rome",
            "origin": "New York",
            "query": "Make Day 1 more relaxed",
            "itinerary_days": existing_days,
            "plan": {"destination_title": "Rome", "overview_summary": "Old Rome plan"},
            "intent": {
                "intent_type": "edit_itinerary",
                "needs_itinerary": True,
            },
        }
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=_failing_llm()
        ):
            result = asyncio.run(plan_itinerary(state))
        self.assertEqual(result["plan"]["itinerary_days"][0]["title"], "Old Rome day")


if __name__ == "__main__":
    unittest.main()
