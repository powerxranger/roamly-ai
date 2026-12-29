"""Tests for upfront infeasibility replies on impossible travel requests."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import ROUTER_PROMPT
from src.agents.quick_reply import QUICK_REPLY_PROMPT, quick_reply
from src.agents.router import classify_intent
from src.graph.workflow import choose_path, enforce_planning_quota
from src.models.trip import Intent


class InfeasibleRouteTests(unittest.TestCase):
    def test_new_trip_requires_travel_time_precheck_across_turns(self):
        self.assertIn(
            "Before choosing 'new_trip', check whether round-trip travel would consume most of the trip",
            ROUTER_PROMPT,
        )
        self.assertIn(
            "even when destination, origin, and duration were gathered across earlier turns",
            ROUTER_PROMPT,
        )
        self.assertIn("if so, choose 'infeasible' instead", ROUTER_PROMPT)

    def test_router_prompt_defines_infeasible_intent_and_mode_phrases(self):
        self.assertIn(
            "'infeasible' when the requested trip is physically impossible or clearly unrealistic as asked",
            ROUTER_PROMPT,
        )
        self.assertIn("car/bus/train across an ocean or between continents", ROUTER_PROMPT)
        self.assertIn(
            "a follow-up insisting on a mode that cannot cover an established route",
            ROUTER_PROMPT,
        )
        self.assertIn(
            "For 'off_topic', 'needs_details', and 'infeasible': Set ALL needs_* flags",
            ROUTER_PROMPT,
        )
        self.assertIn("'by car', 'from car', 'drive', 'road only', 'no flights', and 'only train'", ROUTER_PROMPT)
        self.assertIn("A mode preference that is feasible for the route is NOT infeasible", ROUTER_PROMPT)
        self.assertIn("Leave reply_message null.", ROUTER_PROMPT)

    def test_quick_reply_prompt_handles_impossible_request_fallback(self):
        self.assertIn("If the request is travel-related but physically impossible", QUICK_REPLY_PROMPT)
        self.assertIn("State clearly and kindly that it is not possible as asked", QUICK_REPLY_PROMPT)
        self.assertIn("Never pretend to plan the impossible request", QUICK_REPLY_PROMPT)
        self.assertIn("offer 1 to 2 realistic alternatives", QUICK_REPLY_PROMPT)
        self.assertIn("state a realistic minimum number of days", QUICK_REPLY_PROMPT)

    def test_intent_accepts_infeasible_type(self):
        intent = Intent(
            intent_type="infeasible",
            reply_message=(
                "You can't drive from Bihar to Boston — the route crosses the Atlantic Ocean. "
                "Flying is the practical way; I can also suggest a drivable trip closer to home."
            ),
        )
        self.assertEqual(intent.intent_type, "infeasible")

    def test_infeasible_routes_to_quick_reply_without_charging_quota(self):
        state = {
            "intent": {
                "intent_type": "infeasible",
                "reply_message": "You can't drive from Bihar to Boston.",
            }
        }
        self.assertEqual(choose_path(state), "quick_reply")
        with patch(
            "src.graph.workflow.charge_plan_quota", new=AsyncMock()
        ) as charge:
            asyncio.run(enforce_planning_quota(state))
        charge.assert_not_awaited()

    def test_feasible_mode_preference_still_plans(self):
        self.assertEqual(
            choose_path({"intent": {"intent_type": "new_trip"}}), "plan"
        )

    def test_classify_intent_infeasible_forces_flags_off_and_keeps_reply(self):
        intent = Intent(
            intent_type="infeasible",
            destination="Boston",
            origin="Bihar",
            duration_days=2,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
            reply_message=(
                "You can't drive from Bihar to Boston — the Atlantic Ocean is in the way. "
                "Flying is the practical option, or I can suggest a drivable trip within India."
            ),
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=intent)
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(
                classify_intent(
                    {
                        "query": "2 days",
                        "messages": [],
                        "destination": "Boston",
                        "origin": "Bihar",
                    }
                )
            )
        self.assertEqual(result["intent"]["intent_type"], "infeasible")
        for flag in (
            "needs_flights",
            "needs_hotels",
            "needs_weather",
            "needs_itinerary",
        ):
            self.assertFalse(result["intent"][flag])
        # The router preserves the fields but defers the reply to quick_reply.
        self.assertIsNone(result["intent"]["reply_message"])
        self.assertEqual(result["destination"], "Boston")
        self.assertEqual(result["origin"], "Bihar")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Query:\n2 days", prompt)

    def test_quick_reply_uses_infeasible_explanation_without_extra_llm_call(self):
        reply = (
            "You can't drive from Bihar to Boston — the route crosses the Atlantic Ocean. "
            "Flying is the practical way; want me to plan a flight trip or suggest a drivable route?"
        )
        state = {
            "query": "but i wanted to go only by car, no flights",
            "intent": {"intent_type": "infeasible", "reply_message": reply},
        }
        with patch("src.agents.quick_reply.get_llm") as get_llm:
            result = asyncio.run(quick_reply(state))
        get_llm.assert_not_called()
        self.assertEqual(result["response_type"], "conversation")
        self.assertEqual(result["messages"][0].content, reply)

    def test_quick_reply_fallback_llm_receives_impossible_query(self):
        response = MagicMock()
        response.content = "That trip isn't possible by car. Here are two drivable alternatives."
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=response)
        state = {
            "query": "drive from Bihar to Boston only",
            "intent": {"intent_type": "infeasible"},
        }
        with patch("src.agents.quick_reply.get_llm", return_value=llm):
            result = asyncio.run(quick_reply(state))
        self.assertEqual(result["response_type"], "conversation")
        self.assertIn("isn't possible by car", result["messages"][0].content)
        system_prompt = llm.ainvoke.await_args.args[0][0].content
        self.assertIn("physically impossible", system_prompt)


if __name__ == "__main__":
    unittest.main()
