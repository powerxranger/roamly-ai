"""Tests for road-trip narrowing, hotel base scope, and lodging arithmetic prompts."""

import unittest

from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ITINERARY_PROMPT, ROUTER_PROMPT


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

    def test_itinerary_spreads_road_trip_return_drive_and_states_tradeoff(self):
        self.assertIn("Road-trip return legs and overnight bases:", ITINERARY_PROMPT)
        self.assertIn(
            "use exactly those base cities, visiting order, and night counts as the source of truth",
            ITINERARY_PROMPT,
        )
        self.assertIn("Do not add a new single-night base just to split a drive", ITINERARY_PROMPT)
        self.assertIn("within about 3-4 hours of the departure hub", ITINERARY_PROMPT)
        self.assertIn(
            "put the final night at the hub or within about 1-2 hours of the departure airport",
            ITINERARY_PROMPT,
        )
        self.assertIn("never a 3+ hour drive plus flight", ITINERARY_PROMPT)
        self.assertIn(
            "including how many extra days the full route would need",
            ITINERARY_PROMPT,
        )
        self.assertIn("If a famous full loop needs more days than the trip length", ITINERARY_PROMPT)

    def test_flights_prompt_does_not_promise_full_loop_on_short_trips(self):
        self.assertIn(
            "Overlong loop names: check whether a named full loop fits the trip length at about 3-4 hours of driving per day",
            FLIGHTS_PROMPT,
        )
        self.assertIn("If it needs more days than the trip has", FLIGHTS_PROMPT)
        self.assertIn("Never call it by the full loop name or promise the full loop", FLIGHTS_PROMPT)
        self.assertIn("mention how many days the full loop needs", FLIGHTS_PROMPT)

    def test_itinerary_reconciles_multiple_stays_lodging_total(self):
        self.assertIn(
            "the stays amount equals the sum over every listed stay of (nights × the midpoint of that stay's price_range)",
            ITINERARY_PROMPT,
        )
        self.assertIn(
            "using one room rate unless the plan explicitly books two rooms",
            ITINERARY_PROMPT,
        )


if __name__ == "__main__":
    unittest.main()
