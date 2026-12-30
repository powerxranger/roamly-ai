"""Tests for the up-front trip-duration policy."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.itinerary import plan_itinerary
from src.agents.router import classify_intent
from src.models.trip import Intent


def _state_for_router(query="Plan a trip to Paris from New York in April"):
    return {
        "query": query,
        "destination": "",
        "origin": "",
        "flights": "",
        "hotels": "",
        "itinerary_text": "",
        "llm_calls": 0,
    }


class RouterDurationPolicyTests(unittest.TestCase):
    def test_new_trip_without_duration_is_turned_into_duration_clarification(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Intent(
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
        )
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(_state_for_router()))

        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertIsNone(result["intent"]["duration_days"])
        self.assertIs(result["intent"]["needs_flights"], False)
        self.assertIs(result["intent"]["needs_hotels"], False)
        self.assertIs(result["intent"]["needs_weather"], False)
        self.assertIs(result["intent"]["needs_itinerary"], False)
        # The guard defers the question to quick_reply's LLM for a tailored reply;
        # legacy reply_message is no longer part of the router schema.
        self.assertNotIn("reply_message", result["intent"])
        # Destination/origin/dates are preserved for the next turn.
        self.assertEqual(result["destination"], "Paris")
        self.assertEqual(result["origin"], "New York")
        self.assertEqual(result["travel_dates"], "April")

    def test_new_trip_with_duration_proceeds_normally(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Intent(
                intent_type="new_trip",
                destination="Paris",
                origin="New York",
                travel_dates="April",
                duration_days=5,
                needs_flights=True,
                needs_hotels=True,
                needs_weather=True,
                needs_itinerary=True,
            )
        )
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(_state_for_router()))

        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertEqual(result["intent"]["duration_days"], 5)
        self.assertIs(result["intent"]["needs_itinerary"], True)

    def test_clarification_reply_with_duration_starts_planning(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Intent(
                intent_type="new_trip",
                destination="Paris",
                origin="New York",
                travel_dates="April",
                duration_days=7,
                needs_flights=True,
                needs_hotels=True,
                needs_weather=True,
                needs_itinerary=True,
            )
        )
        state = _state_for_router(query="7 days")
        state["destination"] = "Paris"
        state["origin"] = "New York"
        state["travel_dates"] = "April"
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(state))

        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertEqual(result["intent"]["duration_days"], 7)
        self.assertEqual(result["destination"], "Paris")
        self.assertEqual(result["origin"], "New York")
        self.assertEqual(result["travel_dates"], "April")


class ItineraryDurationPolicyTests(unittest.TestCase):
    def test_itinerary_never_guesses_duration_without_existing_plan(self):
        state = {
            "destination": "Paris",
            "origin": "New York",
            "query": "Plan a trip to Paris",
            "intent": {"intent_type": "new_trip", "needs_itinerary": True},
            "llm_calls": 0,
        }
        with patch("src.agents.itinerary.get_structured_llm") as get_llm:
            with self.assertRaises(RuntimeError) as ctx:
                asyncio.run(plan_itinerary(state))
        get_llm.assert_not_called()
        self.assertIn("requires a trip duration", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
