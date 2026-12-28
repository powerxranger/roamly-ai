"""Tests for final-day day-trip timing, airport transfers, and hotel tier fit prompts."""

import unittest

from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ITINERARY_PROMPT
from src.models.trip import TransitInfo


class DayTripAndTransferPromptTests(unittest.TestCase):
    def test_flights_prompt_requests_airport_transfers_when_flying(self):
        self.assertIn(
            "origin_to_airport_transit: Ground travel guidance from {origin} to the departure airport whenever flying is part of the journey",
            FLIGHTS_PROMPT,
        )
        self.assertIn(
            "airport_to_destination_transit: Ground travel guidance from the arrival airport to {destination} whenever flying is part of the journey",
            FLIGHTS_PROMPT,
        )
        self.assertIn("name the airport train, shuttle, or taxi with typical duration and cost", FLIGHTS_PROMPT)
        self.assertNotIn("ONLY if flying is part of a multi-modal flight journey", FLIGHTS_PROMPT)

    def test_flights_prompt_forbids_multimodal_as_primary_mode(self):
        self.assertIn("Never return 'Multi-modal' as primary_mode", FLIGHTS_PROMPT)
        self.assertIn("2b. mode_summary:", FLIGHTS_PROMPT)
        self.assertIn("Flight + Ground Transfer", FLIGHTS_PROMPT)
        self.assertIn("mode_summary", TransitInfo.model_fields)

    def test_itinerary_prompt_requires_daytrip_timing_and_consistent_tips(self):
        self.assertIn("name the airport transfer from the city back to the airport", ITINERARY_PROMPT)
        self.assertIn("state the return-flight timing", ITINERARY_PROMPT)
        self.assertIn("book a flight departing after 21:00 from FCO", ITINERARY_PROMPT)
        self.assertIn("if no suitably late flight exists, say an extra night is needed", ITINERARY_PROMPT)
        self.assertIn("Keep every tip consistent with the current itinerary", ITINERARY_PROMPT)
        self.assertIn(
            "never mention a sight, ticket, or reservation that is not in the day plan",
            ITINERARY_PROMPT,
        )

    def test_hotels_prompt_does_not_force_luxury_without_budget_or_style(self):
        self.assertIn(
            "replace that slot with another affordable option instead of forcing a Luxury tier",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "include a luxury property only when the traveler asked for luxury or upscale stays",
            HOTELS_PROMPT,
        )
        self.assertIn("otherwise skip ultra-luxury properties", HOTELS_PROMPT)

    def test_transit_model_descriptions_cover_airport_transfers(self):
        self.assertIn(
            "when flying",
            TransitInfo.model_fields["origin_to_airport_transit"].description,
        )
        self.assertIn(
            "when flying",
            TransitInfo.model_fields["airport_to_destination_transit"].description,
        )


if __name__ == "__main__":
    unittest.main()
