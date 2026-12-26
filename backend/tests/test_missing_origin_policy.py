"""Tests for the missing-origin clarification guard in the router."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.router import classify_intent
from src.models.trip import Intent


def _state(query: str = "Plan a 7-day trip to Tokyo and Kyoto in late spring for two people", **overrides):
    state = {
        "query": query,
        "destination": "",
        "origin": "",
        "travel_dates": None,
        "flights": "",
        "hotels": "",
        "itinerary_text": "",
        "llm_calls": 0,
    }
    state.update(overrides)
    return state


def _router_returning(intent: Intent) -> MagicMock:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=intent)
    return llm


class MissingOriginPolicyTests(unittest.TestCase):
    def test_new_trip_without_origin_is_turned_into_origin_clarification(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Tokyo & Kyoto, Japan",
            origin=None,
            travel_dates="late spring",
            duration_days=7,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        with patch(
            "src.agents.router.get_structured_llm",
            return_value=_router_returning(intent),
        ):
            result = asyncio.run(classify_intent(_state()))

        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertIsNone(result["intent"]["origin"])
        self.assertEqual(result["intent"]["duration_days"], 7)
        self.assertIs(result["intent"]["needs_flights"], False)
        self.assertIs(result["intent"]["needs_hotels"], False)
        self.assertIs(result["intent"]["needs_weather"], False)
        self.assertIs(result["intent"]["needs_itinerary"], False)
        reply = result["intent"]["reply_message"].lower()
        self.assertIn("which city will you be traveling from", reply)
        self.assertIn("tokyo & kyoto", reply)
        self.assertIn("7-day", reply)
        # State is preserved for the follow-up turn.
        self.assertEqual(result["destination"], "Tokyo & Kyoto, Japan")
        self.assertEqual(result["origin"], "")
        self.assertEqual(result["travel_dates"], "late spring")

    def test_missing_origin_and_duration_asks_for_both(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Paris",
            origin=None,
            duration_days=None,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        with patch(
            "src.agents.router.get_structured_llm",
            return_value=_router_returning(intent),
        ):
            result = asyncio.run(classify_intent(_state("Plan a trip to Paris")))

        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertIsNone(result["intent"]["duration_days"])
        reply = result["intent"]["reply_message"].lower()
        self.assertIn("which city will you be traveling from", reply)
        self.assertIn("how many days", reply)
        self.assertEqual(result["destination"], "Paris")

    def test_origin_only_follow_up_starts_planning(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Tokyo & Kyoto, Japan",
            origin="San Francisco",
            duration_days=7,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        state = _state(
            "We're flying from San Francisco.",
            destination="Tokyo & Kyoto, Japan",
            travel_dates="late spring",
            llm_calls=1,
        )
        with patch(
            "src.agents.router.get_structured_llm",
            return_value=_router_returning(intent),
        ):
            result = asyncio.run(classify_intent(state))

        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertEqual(result["origin"], "San Francisco")
        self.assertEqual(result["destination"], "Tokyo & Kyoto, Japan")
        self.assertTrue(result["intent"]["needs_itinerary"])

    def test_local_trip_with_established_origin_passes(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Boston",
            origin="Boston (Local)",
            duration_days=3,
            needs_flights=False,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        with patch(
            "src.agents.router.get_structured_llm",
            return_value=_router_returning(intent),
        ):
            result = asyncio.run(
                classify_intent(
                    _state("I live in Boston and want a 3-day staycation")
                )
            )

        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertEqual(result["origin"], "Boston (Local)")
        self.assertTrue(result["intent"]["needs_itinerary"])

    def test_duration_only_clarification_message_is_unchanged(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Paris",
            origin="New York",
            travel_dates="April",
            duration_days=None,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        with patch(
            "src.agents.router.get_structured_llm",
            return_value=_router_returning(intent),
        ):
            result = asyncio.run(
                classify_intent(_state("Plan a trip from New York to Paris in April"))
            )

        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertIn("how many days", result["intent"]["reply_message"].lower())
        self.assertIn("Paris", result["intent"]["reply_message"])
        self.assertEqual(result["intent"]["origin"], "New York")
        self.assertIsNone(result["intent"]["duration_days"])


if __name__ == "__main__":
    unittest.main()
