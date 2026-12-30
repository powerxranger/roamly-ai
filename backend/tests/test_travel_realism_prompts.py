"""Behavior tests for quick-reply handling of unrealistic short trips."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import QUICK_REPLY_PROMPT
from src.agents.quick_reply import quick_reply


class TravelRealismTests(unittest.TestCase):
    def test_quick_reply_uses_router_context_for_short_long_haul_infeasibility(self):
        response = MagicMock()
        response.content = "A 3-day round trip to Sydney is too short; three days leave no meaningful stay."
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=response)
        state = {
            "query": "Plan a 3-day round trip from London to Sydney.",
            "destination": "Sydney",
            "origin": "London",
            "travel_dates": "",
            "intent": {
                "intent_type": "infeasible",
                "destination": "Sydney",
                "origin": "London",
                "duration_days": 3,
            },
            "llm_calls": 0,
        }
        with patch("src.agents.quick_reply.get_llm", return_value=llm):
            result = asyncio.run(quick_reply(state))

        self.assertEqual(result["response_type"], "conversation")
        self.assertIn("too short", result["messages"][0].content)
        system_prompt, human_prompt = llm.ainvoke.await_args.args[0]
        self.assertEqual(system_prompt.content, QUICK_REPLY_PROMPT)
        self.assertIn("Intent: infeasible", human_prompt.content)
        self.assertIn("Destination: Sydney", human_prompt.content)
        self.assertIn("Departure origin: London", human_prompt.content)
        self.assertIn("Plan a 3-day round trip from London to Sydney.", human_prompt.content)


if __name__ == "__main__":
    unittest.main()
