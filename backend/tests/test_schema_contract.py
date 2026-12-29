"""Contract tests for the public plan/response models."""

import unittest

from langchain_core.messages import AIMessage

from src.graph.runner import _build_response
from src.models.trip import BudgetItem, Hotel


class SchemaContractTests(unittest.TestCase):
    def test_hotel_tier_normalizes_to_known_union(self):
        self.assertEqual(Hotel(name="A", tier="boutique").tier, "Boutique")
        self.assertEqual(Hotel(name="B", tier="Luxury").tier, "Luxury")
        self.assertEqual(Hotel(name="C", tier="").tier, "General")
        self.assertEqual(Hotel(name="D", tier="Mid-range").tier, "Recommended")

    def test_budget_item_has_no_per_item_currency(self):
        fields = set(BudgetItem.model_fields)
        self.assertEqual(fields, {"category", "label", "amount"})
        self.assertEqual(BudgetItem(category="stays", label="stays", amount=120).amount, 120)

    def test_response_has_query_and_no_dead_raw_blobs(self):
        result = {
            "messages": [AIMessage(content="Done.")],
            "response_type": "plan",
            "query": "Plan a trip",
            "destination": "Kyoto",
            "plan": {"destination_title": "Kyoto"},
            "flights": "Train details",
            "hotels": "Ryokan details",
            "weather": "Sunny",
            "itinerary_text": "Day 1",
            "followup_suggestions": [],
            "image_query": None,
            "image_kind": "none",
            "llm_calls": 4,
        }
        response = _build_response("thread-1", result)
        self.assertEqual(response["query"], "Plan a trip")
        self.assertEqual(response["flight_results"], "Train details")
        self.assertEqual(response["itinerary"], "Day 1")
        self.assertNotIn("hotel_results", response)
        self.assertNotIn("weather_results", response)


if __name__ == "__main__":
    unittest.main()
