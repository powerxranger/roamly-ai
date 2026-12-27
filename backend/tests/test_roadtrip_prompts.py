"""Tests for road-trip narrowing, hotel base scope, and lodging arithmetic prompts."""

import unittest

from src.agents.prompts import HOTELS_PROMPT, ITINERARY_PROMPT, ROUTER_PROMPT


class RoadTripConsistencyPromptTests(unittest.TestCase):
    def test_router_route_cities_must_be_city_names(self):
        self.assertIn(
            "Use a city name for both fields, never a country or region",
            ROUTER_PROMPT,
        )
        self.assertIn("'Reykjavik', not 'Iceland'", ROUTER_PROMPT)

    def test_hotels_narrow_overlong_road_trip_bases(self):
        self.assertIn(
            "keep every stay inside the realistic regional route the itinerary can cover",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "never add distant bases from the rest of the loop (such as Akureyri)",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "make the final stay the hub or a base near its airport",
            HOTELS_PROMPT,
        )

    def test_itinerary_spreads_road_trip_return_drive_and_states_tradeoff(self):
        self.assertIn(
            "Road-trip return legs: for regional road-trip loops",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "Spread the return drive over two days with an intermediate overnight stop",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "keep the final night at the hub or within about 1-2 hours of the departure airport",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "including how many extra days the full route would need",
            ITINERARY_PROMPT,
        )

    def test_itinerary_reconciles_multiple_stays_lodging_total(self):
        self.assertIn(
            "the stays line equals the sum over every listed stay of (nights × the midpoint of that stay's price_range)",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "using one room rate unless the plan explicitly books two rooms",
            ITINERARY_PROMPT,
        )


if __name__ == "__main__":
    unittest.main()
