"""Contract tests for the public plan/response models."""

import unittest
from typing import get_type_hints

from langchain_core.messages import AIMessage

from src.graph.runner import _build_response
from src.graph.state import PlanBranchInput, PlanBranchState, TripState
from src.models.trip import BudgetItem, Hotel, Intent, Itinerary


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

    def test_removed_legacy_fields_are_not_in_agent_schemas(self):
        self.assertNotIn("reply_message", Intent.model_fields)
        self.assertNotIn("duration_rationale", Itinerary.model_fields)
        # Older serialized payloads carrying removed fields still validate.
        legacy_intent = Intent(intent_type="off_topic", reply_message="legacy text")
        legacy_itinerary = Itinerary(duration_rationale="legacy rationale", days=[])
        self.assertEqual(legacy_intent.intent_type, "off_topic")
        self.assertEqual(legacy_itinerary.days, [])

    def test_graph_state_schemas_share_a_single_core_definition(self):
        trip = set(get_type_hints(TripState))
        branch_state = set(get_type_hints(PlanBranchState))
        branch_input = set(get_type_hints(PlanBranchInput))
        self.assertEqual(
            branch_state,
            trip - {"essentials", "answer_source", "skip_quota"},
        )
        self.assertEqual(branch_input, branch_state - {"messages", "llm_calls"})
        self.assertIn("messages", trip)
        self.assertIn("llm_calls", trip)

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
