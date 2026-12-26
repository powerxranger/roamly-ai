"""Tests for weather provenance routing and plan quality prompt guards."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import HOTELS_PROMPT, ITINERARY_PROMPT, WEATHER_PROMPT
from src.agents.weather import (
    _forecast_covers_timeline,
    _has_concrete_timeline,
    check_weather,
)
from src.models.trip import Weather


class ForecastWindowTests(unittest.TestCase):
    def test_matching_month_and_days_use_forecast(self):
        self.assertTrue(
            _forecast_covers_timeline("Nov 12 to 15", ["2026-11-12", "2026-11-13"])
        )
        self.assertTrue(
            _forecast_covers_timeline("November 13", ["2026-11-12", "2026-11-13"])
        )
        self.assertTrue(
            _forecast_covers_timeline("2026-11-13", ["2026-11-12", "2026-11-13"])
        )
        self.assertTrue(_forecast_covers_timeline("tomorrow", ["2026-11-12"]))
        self.assertTrue(_forecast_covers_timeline("this weekend", ["2026-11-12"]))

    def test_future_or_past_months_do_not_use_forecast(self):
        self.assertFalse(_forecast_covers_timeline("July 2027", ["2026-11-12"]))
        self.assertFalse(
            _forecast_covers_timeline("in September", ["2026-12-26", "2026-12-27"])
        )
        self.assertFalse(_forecast_covers_timeline("late spring", ["2026-12-26"]))
        self.assertFalse(
            _forecast_covers_timeline("May 10 to May 15", ["2026-12-26"])
        )
        self.assertFalse(
            _forecast_covers_timeline("Nov 20", ["2026-11-12", "2026-11-13"])
        )

    def test_missing_dates_do_not_use_forecast(self):
        self.assertFalse(_forecast_covers_timeline("", ["2026-11-12"]))
        self.assertFalse(_forecast_covers_timeline("Not specified", ["2026-11-12"]))

    def test_vague_duration_words_are_not_concrete_timelines(self):
        self.assertFalse(_has_concrete_timeline("weekend"))
        self.assertFalse(_has_concrete_timeline("long weekend"))
        self.assertFalse(_has_concrete_timeline(""))
        self.assertTrue(_has_concrete_timeline("late spring"))
        self.assertTrue(_has_concrete_timeline("April"))
        self.assertTrue(_has_concrete_timeline("July 2027"))
        self.assertTrue(_has_concrete_timeline("May 10 to May 15"))
        self.assertTrue(_has_concrete_timeline("this weekend"))
        self.assertTrue(_has_concrete_timeline("next weekend"))


def _weather_llm() -> MagicMock:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(
        return_value=Weather(
            timeline="x",
            current_conditions="Typical seasonal conditions",
            temperature="18°C - 25°C",
            forecast_summary="Seasonal summary.",
            packing_list=["Light layers"],
            source="openweather",
        )
    )
    return llm


class WeatherSeasonalRoutingTests(unittest.TestCase):
    def test_future_month_uses_seasonal_climate_search_not_live_forecast(self):
        state = {
            "destination": "Iceland",
            "travel_dates": "July",
            "intent": {
                "primary_city": "Reykjavik",
                "needs_weather": True,
                "travel_dates": "July",
            },
            "llm_calls": 0,
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-12-26",
                    "day": "Saturday",
                    "temp_max": 2.0,
                    "temp_min": -4.0,
                    "weather": "Snow",
                    "humidity": 80,
                    "rain_probability": 90,
                },
            ]
        }
        llm = _weather_llm()
        search = AsyncMock(
            return_value="Reykjavik in July: average highs 13°C, lows 8°C, cool and breezy."
        )
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertEqual(result["weather_data"]["timeline"], "July")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("SEASONAL CLIMATE GUIDANCE", prompt)
        self.assertIn("Reykjavik in July", prompt)
        self.assertNotIn("Daytime: 2.0°C", prompt)
        self.assertIn("Reykjavik", search.await_args.args[0])
        self.assertIn("July", search.await_args.args[0])

    def test_no_dates_asks_for_general_seasonal_guidance(self):
        state = {
            "destination": "Rome",
            "intent": {"primary_city": "Rome", "needs_weather": True},
            "llm_calls": 0,
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-12-26",
                    "day": "Saturday",
                    "temp_max": 8.0,
                    "temp_min": 2.0,
                    "weather": "Rain",
                    "humidity": 85,
                    "rain_probability": 80,
                },
            ]
        }
        llm = _weather_llm()
        search = AsyncMock(
            return_value="Rome climate by month: mild springs, hot summers, cool winters."
        )
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertIsNone(result["weather_data"]["timeline"])
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("NO TRAVEL DATES", prompt)
        self.assertIn("Not specified", prompt)
        self.assertNotIn("Daytime: 8.0°C", prompt)
        self.assertIn("by month", search.await_args.args[0])

    def test_vague_weekend_uses_undated_seasonal_guidance(self):
        state = {
            "destination": "Rome",
            "travel_dates": "weekend",
            "intent": {
                "primary_city": "Rome",
                "needs_weather": True,
                "travel_dates": "weekend",
            },
            "llm_calls": 0,
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-12-27",
                    "day": "Sunday",
                    "temp_max": 9.0,
                    "temp_min": 3.0,
                    "weather": "Rain",
                    "humidity": 85,
                    "rain_probability": 80,
                },
            ]
        }
        llm = _weather_llm()
        search = AsyncMock(
            return_value="Rome climate by month: mild springs, hot summers, cool winters."
        )
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertIsNone(result["weather_data"]["timeline"])
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("NO TRAVEL DATES", prompt)
        self.assertIn("Not specified", prompt)
        self.assertNotIn("Daytime: 9.0°C", prompt)
        self.assertIn("by month", search.await_args.args[0])

    def test_live_forecast_is_used_when_dates_match_window(self):
        state = {
            "destination": "Tokyo",
            "travel_dates": "Nov 12 to 13",
            "intent": {
                "primary_city": "Tokyo",
                "needs_weather": True,
                "travel_dates": "Nov 12 to 13",
            },
            "llm_calls": 0,
        }
        forecast = {
            "daily_forecast": [
                {
                    "date": "2026-11-12",
                    "day": "Thursday",
                    "temp_max": 21.0,
                    "temp_min": 14.0,
                    "weather": "Sunny",
                    "humidity": 48,
                    "rain_probability": 0,
                },
            ]
        }
        llm = _weather_llm()
        search = AsyncMock()
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        self.assertEqual(result["weather_data"]["source"], "openweather")
        search.assert_not_awaited()
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("LIVE FORECAST", prompt)
        self.assertIn("Daytime: 21.0°C", prompt)


class QualityPromptGuardTests(unittest.TestCase):
    def test_hotels_prompt_distributes_multi_city_stays(self):
        self.assertIn("distribute the stays across those places", HOTELS_PROMPT)
        self.assertIn("each place gets at least one stay", HOTELS_PROMPT)
        self.assertIn("name the city in each hotel's location field", HOTELS_PROMPT)

    def test_itinerary_prompt_has_pacing_seasonal_and_budget_rules(self):
        self.assertIn("Departure day (last day)", ITINERARY_PROMPT)
        self.assertIn("realistic regional route", ITINERARY_PROMPT)
        self.assertIn("cherry blossoms peak late March to early April", ITINERARY_PROMPT)
        self.assertIn("Total for 2 travelers", ITINERARY_PROMPT)
        self.assertIn("compact itemized breakdown", ITINERARY_PROMPT)
        self.assertIn(
            "Use ONE currency for the total and every component", ITINERARY_PROMPT
        )
        self.assertIn(
            "the itemized components must sum exactly to the stated total",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "Never quote a total that the listed hotels and transit make impossible",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "Only state prices, pass policies, or ticket rules that appear in the research context",
            ITINERARY_PROMPT,
        )
        self.assertIn("never pair a sunrise hike", ITINERARY_PROMPT)

    def test_weather_prompt_forbids_inventing_or_misreading_forecast(self):
        self.assertIn("Use ONLY the data above", WEATHER_PROMPT)
        self.assertIn("SEASONAL CLIMATE GUIDANCE", WEATHER_PROMPT)
        self.assertIn(
            "without assuming a month or season the traveler did not state",
            WEATHER_PROMPT,
        )


if __name__ == "__main__":
    unittest.main()
