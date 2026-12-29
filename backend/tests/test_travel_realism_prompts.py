"""Tests for duration realism, verified flight routes, and international advisory prompts."""

import unittest

from src.agents.prompts import FLIGHTS_PROMPT, ITINERARY_PROMPT, QUICK_REPLY_PROMPT, ROUTER_PROMPT


class TravelRealismPromptTests(unittest.TestCase):
    def test_short_long_haul_trip_is_infeasible_with_realistic_minimum(self):
        self.assertIn(
            "a 3-day round trip where most of each day is consumed by long-haul travel or an international border crossing with visa formalities",
            ROUTER_PROMPT,
        )
        self.assertNotIn("9-10+ hours", ROUTER_PROMPT)
        self.assertNotIn("7-10 days", ROUTER_PROMPT)
        self.assertIn(
            "If the only problem is an unrealistically short duration, explain that the trip is too short for the travel time and state a realistic minimum number of days",
            QUICK_REPLY_PROMPT,
        )
        self.assertIn(
            "check visa eligibility and government travel advisories before booking",
            QUICK_REPLY_PROMPT,
        )

    def test_flights_prompt_requires_verified_routes_and_carriers(self):
        self.assertIn("Verified routes and carriers only:", FLIGHTS_PROMPT)
        self.assertIn(
            "Never invent direct flights, codeshare connections, or carriers",
            FLIGHTS_PROMPT,
        )
        self.assertIn(
            "No verified direct flights on this route; check current options via a third country",
            FLIGHTS_PROMPT,
        )
        self.assertIn(
            "Never guess carriers or pad the list with generic airlines",
            FLIGHTS_PROMPT,
        )
        self.assertIn(
            "verify visa eligibility, entry restrictions, and government travel advisories before booking",
            FLIGHTS_PROMPT,
        )

    def test_itinerary_adds_international_visa_advisory_tip(self):
        self.assertIn(
            "For international trips where origin and destination are in different countries, include one short recommendation telling the traveler to check visa eligibility, entry restrictions for their passport, and government travel advisories before booking.",
            ITINERARY_PROMPT,
        )


if __name__ == "__main__":
    unittest.main()
