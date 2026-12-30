"""Tests for final-day day-trip timing, airport transfers, and hotel tier fit prompts."""

import unittest

from src.models.trip import TransitInfo


class DayTripAndTransferPromptTests(unittest.TestCase):
    def test_transit_schema_forbids_multimodal_primary_mode(self):
        self.assertIn("Multi-modal", TransitInfo.model_fields["primary_mode"].description)
        self.assertIn("mode_summary", TransitInfo.model_fields["primary_mode"].description)
        self.assertIn("Flight + Ground Transfer", TransitInfo.model_fields["route_type"].description)
        self.assertIn("mode_summary", TransitInfo.model_fields)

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
