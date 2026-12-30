"""Tests for road-trip narrowing, hotel base scope, and lodging arithmetic prompts."""

import unittest

from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ROUTER_PROMPT
from src.utils.budget import reconcile_budget_items


class RoadTripConsistencyPromptTests(unittest.TestCase):
    def test_router_route_cities_must_be_city_names(self):
        self.assertIn(
            "Use a city name for both fields, never a country or region",
            ROUTER_PROMPT,
        )
        self.assertIn("for example a city name, not its country name", ROUTER_PROMPT)

    def test_hotels_narrow_overlong_road_trip_bases(self):
        self.assertIn(
            "Route scope check first: if the request names a full loop or ring route",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "an overlong loop stays inside the compact regional route the itinerary can cover",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "never add far-side or northern bases from the rest of the loop",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "make the final stay the hub or a base near its airport",
            HOTELS_PROMPT,
        )

    def test_flights_prompt_does_not_promise_full_loop_on_short_trips(self):
        self.assertIn(
            "Overlong loop names: check whether a named full loop fits the trip length at about 3-4 hours of driving per day",
            FLIGHTS_PROMPT,
        )
        self.assertIn("If it needs more days than the trip has", FLIGHTS_PROMPT)
        self.assertIn("Never call it by the full loop name or promise the full loop", FLIGHTS_PROMPT)
        self.assertIn("mention how many days the full loop needs", FLIGHTS_PROMPT)

    def test_multiple_stays_lodging_total_uses_each_hotels_midpoint_and_nights(self):
        items = [
            {"category": "transport", "label": "train", "amount": 100},
            {"category": "stays", "label": "stays", "amount": 1},
        ]
        hotels = [
            {"name": "City A Stay", "city": "A", "nights": 2, "price_range": "$100 - $200/night"},
            {"name": "City B Stay", "city": "B", "nights": 3, "price_range": "$150 - $250/night"},
        ]
        result = reconcile_budget_items(
            items,
            hotel_data=hotels,
            total_nights=5,
            selected_stay=None,
            budget_scope="total",
            traveler_count=2,
        )
        stays = next(item for item in result if item["category"] == "stays")
        self.assertAlmostEqual(stays["amount"], 2 * 150 + 3 * 200)


if __name__ == "__main__":
    unittest.main()
