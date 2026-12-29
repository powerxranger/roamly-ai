"""Tests for weather provenance routing and plan quality prompt guards."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import (
    FLIGHTS_PROMPT,
    HOTELS_PROMPT,
    ITINERARY_PROMPT,
    ROUTER_PROMPT,
    WEATHER_PROMPT,
)
from src.agents.weather import (
    _forecast_covers_timeline,
    _has_concrete_timeline,
    _timeline_is_concrete,
    check_weather,
)
from src.models.trip import Hotel, HotelList, Intent, Weather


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

    def test_short_season_words_need_word_boundaries(self):
        # Substring matching used to treat "waterfall" / "rainfall" as "fall".
        self.assertFalse(_has_concrete_timeline("waterfall tour"))
        self.assertFalse(_has_concrete_timeline("rainfall data"))
        self.assertFalse(_has_concrete_timeline("Springfield"))
        self.assertTrue(_has_concrete_timeline("fall"))
        self.assertTrue(_has_concrete_timeline("spring break"))
        self.assertTrue(_has_concrete_timeline("winter"))


class TimelinePrecisionTests(unittest.TestCase):
    def test_precision_overrides_heuristic(self):
        self.assertTrue(_timeline_is_concrete("late spring", "season"))
        self.assertTrue(_timeline_is_concrete("May 10 to May 15", "exact"))
        self.assertTrue(_timeline_is_concrete("in April", "month"))
        # Router says the wording is not a date, even if a wordlist would match.
        self.assertFalse(_timeline_is_concrete("April", "unspecified"))
        self.assertFalse(_timeline_is_concrete("", "season"))
        # Missing/unknown precision (older state) falls back to the heuristic.
        self.assertFalse(_timeline_is_concrete("weekend", None))
        self.assertTrue(_timeline_is_concrete("April", None))


class RouterTimelinePrecisionTests(unittest.TestCase):
    def test_intent_defaults_timeline_precision_to_unspecified(self):
        self.assertEqual(
            Intent(intent_type="off_topic").timeline_precision, "unspecified"
        )

    def test_router_prompt_requests_timeline_precision(self):
        self.assertIn("timeline_precision", ROUTER_PROMPT)
        self.assertIn("'3-day weekend'", ROUTER_PROMPT)

    def test_router_returns_timeline_precision(self):
        from src.agents.router import classify_intent

        intent = Intent(
            intent_type="new_trip",
            destination="Tokyo & Kyoto, Japan",
            origin="San Francisco",
            duration_days=7,
            travel_dates="late spring",
            timeline_precision="season",
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=intent)
        state = {
            "query": "Plan a 7-day trip from San Francisco to Tokyo and Kyoto in late spring",
            "destination": "",
            "origin": "",
            "flights": "",
            "hotels": "",
            "itinerary_text": "",
            "llm_calls": 0,
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(state))

        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertEqual(result["intent"]["timeline_precision"], "season")
        self.assertEqual(result["travel_dates"], "late spring")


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

    def test_router_unspecified_precision_ignores_month_word(self):
        state = {
            "destination": "Rome",
            "travel_dates": "April",
            "intent": {
                "primary_city": "Rome",
                "needs_weather": True,
                "travel_dates": "April",
                "timeline_precision": "unspecified",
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
        search = AsyncMock(return_value="Rome climate by month: mild springs and hot summers.")
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        # The router's structured field wins over the wordlist heuristic.
        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertIsNone(result["weather_data"]["timeline"])
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("NO TRAVEL DATES", prompt)
        self.assertIn("by month", search.await_args.args[0])

    def test_router_season_precision_overrides_wordlist_miss(self):
        state = {
            "destination": "Tokyo",
            "travel_dates": "hanami time",
            "intent": {
                "primary_city": "Tokyo",
                "needs_weather": True,
                "travel_dates": "hanami time",
                "timeline_precision": "season",
            },
            "llm_calls": 0,
        }
        forecast = {"daily_forecast": []}
        llm = _weather_llm()
        search = AsyncMock(return_value="Tokyo hanami time: mild spring weather 10-20°C.")
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value=forecast),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        # A word the heuristic does not know is still treated as a season
        # because the router classified it as one.
        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertEqual(result["weather_data"]["timeline"], "hanami time")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("SEASONAL CLIMATE GUIDANCE", prompt)
        self.assertIn("hanami time", prompt)
        self.assertIn("hanami time", search.await_args.args[0])

    def test_weather_falls_back_to_general_guidance_when_search_unavailable(self):
        state = {
            "destination": "New York City",
            "travel_dates": "October",
            "intent": {
                "primary_city": "New York City",
                "needs_weather": True,
                "travel_dates": "October",
                "timeline_precision": "month",
            },
            "llm_calls": 0,
        }
        llm = _weather_llm()
        search = AsyncMock(
            side_effect=RuntimeError(
                "Tavily search unavailable: Search failed (status 432)"
            )
        )
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value={"daily_forecast": []}),
        ), patch("src.agents.weather.tavily_mcp_search", new=search), patch(
            "src.agents.weather.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(check_weather(state))

        self.assertEqual(result["weather_data"]["source"], "general_guidance")
        self.assertEqual(result["weather_data"]["timeline"], "October")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("NO LIVE SOURCE AVAILABLE", prompt)
        self.assertIn("October", prompt)
        self.assertNotIn("usage limit", prompt.lower())
        self.assertNotIn("status 432", prompt)
        self.assertIn("General seasonal guidance", result["weather"])

    def test_empty_weather_output_is_retried_once(self):
        state = {
            "destination": "Rome",
            "travel_dates": "May 10 to May 15",
            "intent": {
                "primary_city": "Rome",
                "needs_weather": True,
                "travel_dates": "May 10 to May 15",
                "timeline_precision": "exact",
            },
            "llm_calls": 0,
        }
        llm = _weather_llm()
        valid = llm.ainvoke.return_value
        empty_weather = Weather()  # every field left at its default (empty)
        llm.ainvoke = AsyncMock(side_effect=[empty_weather, valid])
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value={"daily_forecast": []}),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="Rome in May: warm, 20-25°C."),
        ), patch("src.agents.weather.get_structured_llm", return_value=llm):
            result = asyncio.run(check_weather(state))

        self.assertEqual(llm.ainvoke.await_count, 2)
        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertEqual(result["weather_data"]["temperature"], "18°C - 25°C")

    def test_empty_weather_output_twice_raises_on_new_trip(self):
        state = {
            "destination": "Rome",
            "travel_dates": "October",
            "intent": {
                "primary_city": "Rome",
                "needs_weather": True,
                "travel_dates": "October",
                "timeline_precision": "month",
            },
            "llm_calls": 0,
        }
        llm = _weather_llm()
        llm.ainvoke = AsyncMock(side_effect=[Weather(), Weather()])
        with patch(
            "src.agents.weather.forecast_mcp_search",
            new=AsyncMock(return_value={"daily_forecast": []}),
        ), patch(
            "src.agents.weather.tavily_mcp_search",
            new=AsyncMock(return_value="Rome in October: mild."),
        ), patch("src.agents.weather.get_structured_llm", return_value=llm):
            with self.assertRaises(RuntimeError):
                asyncio.run(check_weather(state))
        self.assertEqual(llm.ainvoke.await_count, 2)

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
    def test_hotels_prompt_groups_multi_city_stays_by_base_city(self):
        self.assertIn("return exactly ONE recommended hotel per base city", HOTELS_PROMPT)
        self.assertIn("in that same visiting order", HOTELS_PROMPT)
        self.assertIn(
            "never force a Luxury/Boutique/Value spread across different cities",
            HOTELS_PROMPT,
        )
        self.assertIn("nights across all stays must sum", HOTELS_PROMPT)
        self.assertIn("Set city to the city/base name", HOTELS_PROMPT)
        self.assertIn("never combine two cities in one card's city field", HOTELS_PROMPT)
        self.assertIn("Leave city empty and nights null", HOTELS_PROMPT)
        self.assertIn(
            "spread the stays along the route at sensible overnight stops", HOTELS_PROMPT
        )
        self.assertIn(
            "Do not list out-of-season amenities such as winter-only viewing or festivals in summer",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "The city and nights you set become the authoritative overnight bases",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "When the Accommodation Context lists one stay per city with nights",
            ITINERARY_PROMPT,
        )

    def test_hotel_model_normalizes_optional_city_and_nights(self):
        blank = Hotel(name="Example", city="  ", nights="0")
        self.assertIsNone(blank.city)
        self.assertIsNone(blank.nights)

        stay = Hotel(name="Example", city=" Boston ", nights="4")
        self.assertEqual(stay.city, "Boston")
        self.assertEqual(stay.nights, 4)

    def test_hotels_agent_preserves_city_nights_and_trip_nights(self):
        from src.agents.hotels import find_hotels

        state = {
            "destination": "United States East Coast",
            "query": "east coast and 15 days",
            "intent": {
                "needs_hotels": True,
                "duration_days": 15,
                "currency_code": "USD",
                "refinement_summary": "15-day East Coast route",
                "hotel_search_query": "East Coast hotels",
            },
            "llm_calls": 0,
        }
        mock_hotels = HotelList(
            hotels=[
                Hotel(
                    name="The Liberty Hotel",
                    tier="Luxury",
                    city="Boston",
                    nights=4,
                    price_range="$450 - $700/night",
                    location="Beacon Hill, Boston, MA",
                    description="Historic luxury hotel.",
                ),
                Hotel(
                    name="Hotel Beacon",
                    tier="Boutique",
                    city="New York City",
                    nights=5,
                    price_range="$250 - $400/night",
                    location="Upper West Side, New York City, NY",
                    description="Boutique hotel near Central Park.",
                ),
                Hotel(
                    name="Hampton Inn Washington, D.C./White House",
                    tier="Value",
                    city="Washington, D.C.",
                    nights=5,
                    price_range="$150 - $250/night",
                    location="Downtown, Washington, D.C.",
                    description="Value hotel near the White House.",
                ),
            ]
        )
        mock_structured_llm = MagicMock()
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_hotels)

        with patch(
            "src.agents.hotels.tavily_mcp_search",
            new=AsyncMock(return_value="context"),
        ), patch(
            "src.agents.hotels.get_structured_llm",
            return_value=mock_structured_llm,
        ):
            result = asyncio.run(find_hotels(state))

        prompt = mock_structured_llm.ainvoke.await_args.args[0][1].content
        self.assertIn("15 days / 14 nights", prompt)
        self.assertIn("total of 14 nights", prompt)
        self.assertIn("Currency Rule: Quote every price in USD ($).", prompt)
        self.assertEqual(
            [h["city"] for h in result["hotel_data"]],
            ["Boston", "New York City", "Washington, D.C."],
        )
        self.assertEqual(sum(h["nights"] for h in result["hotel_data"]), 14)
        self.assertIn("- Base: Boston (4 nights)", result["hotels"])

    def test_prompts_require_consistent_currency_and_budget_fit(self):
        self.assertIn("Currency Rule: {currency_rule}", FLIGHTS_PROMPT)
        self.assertIn("Include the return airport too", FLIGHTS_PROMPT)
        self.assertIn(
            "State the arrival and return airports or cities explicitly",
            FLIGHTS_PROMPT,
        )
        self.assertIn("Currency Rule: {currency_rule}", HOTELS_PROMPT)
        self.assertIn(
            "quote every nightly price_range according to the Currency Rule above",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "Budget fit: when the traveler states a total or per-person budget",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "Drop any tier (including the Luxury option) the traveler cannot afford",
            HOTELS_PROMPT,
        )
        self.assertIn("Currency Rule: {currency_rule}", ITINERARY_PROMPT)
        self.assertIn(
            "With an AUD, CAD, NZD, or SGD total, write the code next to every component",
            ITINERARY_PROMPT,
        )
        self.assertIn("never average across alternatives", ITINERARY_PROMPT)
        self.assertIn(
            "every stay, transit option, and paid activity you recommend must fit inside it",
            ITINERARY_PROMPT,
        )
        self.assertIn("The summary must match the itinerary and stays exactly", ITINERARY_PROMPT)
        self.assertIn("Return logistics: resolve the return flight explicitly", ITINERARY_PROMPT)
        self.assertIn("never leave the return as an unresolved either/or", ITINERARY_PROMPT)
        self.assertIn(
            "Final overnight base: the last night must be in the city the traveler flies home from",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "if the return flight leaves from a city, stay the last night there rather than in a nearby town",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "never silently rewrite the dates to make the activity fit",
            ITINERARY_PROMPT,
        )

    def test_itinerary_prompt_has_pacing_seasonal_and_budget_rules(self):
        self.assertIn("Departure day (last day)", ITINERARY_PROMPT)
        self.assertIn("plan a well-paced regional route instead", ITINERARY_PROMPT)
        self.assertIn("Align seasonal highlights with the stated travel dates", ITINERARY_PROMPT)
        self.assertIn("midpoint of that stay's price_range", ITINERARY_PROMPT)
        self.assertIn("a 6-day trip has 5 nights", ITINERARY_PROMPT)
        self.assertIn(
            "Keep multi-stop sightseeing off arrival day",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "If the traveler explicitly asks for an activity or day trip on the final day",
            ITINERARY_PROMPT,
        )
        self.assertIn("include the day-trip cost in the budget", ITINERARY_PROMPT)
        self.assertIn("show the converted rate", ITINERARY_PROMPT)
        self.assertIn("make that day a transfer day", ITINERARY_PROMPT)
        self.assertIn(
            "Begin overview_summary with the actual route and the reason",
            ITINERARY_PROMPT,
        )
        self.assertIn("Total for 2 travelers", ITINERARY_PROMPT)
        self.assertIn("with the itemized breakdown in the form", ITINERARY_PROMPT)
        self.assertIn(
            "Use ONE currency for the total and every component", ITINERARY_PROMPT
        )
        self.assertIn(
            "The items must sum exactly to the total",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "never quote a total the listed hotels and transit make impossible",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "Only state prices, pass policies, or ticket rules that appear in the research context",
            ITINERARY_PROMPT,
        )
        self.assertIn("never pair a sunrise hike", ITINERARY_PROMPT)
        self.assertIn(
            "never cram a route that needs more days than the traveler has",
            ITINERARY_PROMPT,
        )
        self.assertIn("If a famous full loop needs more days than the trip length", ITINERARY_PROMPT)
        self.assertIn("rename destination and destination_title", ITINERARY_PROMPT)
        self.assertIn("never keep the original route name", ITINERARY_PROMPT)
        self.assertIn(
            "Keep overnight bases continuous and consistent", ITINERARY_PROMPT
        )
        self.assertIn(
            "within about 1.5-2 hours of the departure airport", ITINERARY_PROMPT
        )
        self.assertIn(
            "Never plan to return a rental car before the last drive is finished",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "Do not present out-of-season features as highlights",
            ITINERARY_PROMPT,
        )
        self.assertIn("a trip of N days has N-1 nights", ITINERARY_PROMPT)

    def test_essentials_prompt_requests_balanced_but_flexible_list_counts(self):
        from src.agents.prompts import ESSENTIALS_PROMPT

        self.assertIn("exactly 8 essential phrases", ESSENTIALS_PROMPT)
        self.assertIn("exactly 4 short, destination-specific etiquette", ESSENTIALS_PROMPT)
        self.assertIn("exactly 4 local specialties", ESSENTIALS_PROMPT)
        self.assertIn("exactly 2 short ATM", ESSENTIALS_PROMPT)
        self.assertIn("exactly 4 local transport", ESSENTIALS_PROMPT)
        self.assertIn("exactly 4 short, practical safety notes", ESSENTIALS_PROMPT)
        self.assertIn("2 to 4 emergency contacts", ESSENTIALS_PROMPT)
        self.assertNotIn("even number of items in every list", ESSENTIALS_PROMPT)
        self.assertIn("Never invent a phone number.", ESSENTIALS_PROMPT)
        self.assertIn(
            "Use ONLY numbers explicitly present in the Live Destination Research above.",
            ESSENTIALS_PROMPT,
        )

    def test_weather_prompt_forbids_inventing_or_misreading_forecast(self):
        self.assertIn("Use ONLY the data above", WEATHER_PROMPT)
        self.assertIn("ONE compact temperature range only", WEATHER_PROMPT)
        self.assertIn("Never add parenthetical labels", WEATHER_PROMPT)
        self.assertIn("never list separate seasonal ranges", WEATHER_PROMPT)
        self.assertIn("SEASONAL CLIMATE GUIDANCE", WEATHER_PROMPT)
        self.assertIn(
            "without assuming a month or season the traveler did not state",
            WEATHER_PROMPT,
        )
        self.assertIn("Do not open any field with a disclaimer", WEATHER_PROMPT)
        self.assertIn("ONE short phrase or sentence (max ~12 words)", WEATHER_PROMPT)
        self.assertIn("ONE concise travel-window sentence (max ~20 words)", WEATHER_PROMPT)
        self.assertIn("4 to 6 short packing items", WEATHER_PROMPT)
        self.assertIn("NO LIVE SOURCE AVAILABLE", WEATHER_PROMPT)
        self.assertIn(
            "Never mention search errors, quotas, or outages", WEATHER_PROMPT
        )

    def test_prompts_keep_plan_copy_compact(self):
        self.assertIn("Keep this field to one compact line", ITINERARY_PROMPT)
        self.assertIn("Do not restate the itemized budget breakdown", ITINERARY_PROMPT)
        self.assertIn("one short plain sentence (max ~18 words)", ITINERARY_PROMPT)
        self.assertIn(
            "one short plain-prose description sentence (max ~22 words)", HOTELS_PROMPT
        )

    def test_prompts_and_schema_descriptions_avoid_eval_city_examples(self):
        from src.agents import prompts as prompt_templates
        from src.models import trip as trip_models

        chunks = [
            value
            for name in dir(prompt_templates)
            if name.endswith("_PROMPT")
            for value in [getattr(prompt_templates, name)]
            if isinstance(value, str)
        ]
        for name in dir(trip_models):
            obj = getattr(trip_models, name)
            if (
                isinstance(obj, type)
                and getattr(obj, "__module__", "") == trip_models.__name__
                and hasattr(obj, "model_fields")
            ):
                for field in obj.model_fields.values():
                    if field.description:
                        chunks.append(field.description)
        combined = "\n".join(chunks)
        for term in (
            "Tokyo",
            "Kyoto",
            "Lisbon",
            "Porto",
            "Bangkok",
            "Phuket",
            "Koh Lanta",
            "Bagdogra",
            "Jaipur",
            "Delhi",
            "Mumbai",
            "Bangalore",
            "Boston",
            "Marine Drive",
            "Vada pav",
            "Old Delhi",
            "Nara",
        ):
            self.assertNotIn(term, combined)


if __name__ == "__main__":
    unittest.main()
