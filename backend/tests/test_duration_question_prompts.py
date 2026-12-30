"""Tests for tailored clarifying questions when trip length is missing."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import QUICK_REPLY_PROMPT
from src.agents.quick_reply import quick_reply
from src.agents.router import classify_intent
from src.models.trip import Intent


class TailoredDurationQuestionTests(unittest.TestCase):
    def test_router_defers_conversational_replies_to_quick_reply(self):
        intent = Intent(
            intent_type="needs_details",
            destination="Lisbon",
            duration_days=None,
            reply_message="This router text must not be used.",
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=intent)
        state = {
            "query": "Plan a trip to Lisbon in April",
            "destination": "",
            "origin": "",
            "messages": [],
            "llm_calls": 0,
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(state))
        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertIsNone(result["intent"]["reply_message"])

    def test_quick_reply_prompt_asks_contextual_duration_question(self):
        self.assertIn(
            "ask one specific question about how many days they plan to stay, tailored to what is already known",
            QUICK_REPLY_PROMPT,
        )
        self.assertIn("Avoid a generic one-size-fits-all duration range", QUICK_REPLY_PROMPT)
        self.assertNotIn("3-5 days", QUICK_REPLY_PROMPT)
        self.assertIn(
            "If they seem flexible or ask for guidance, you may offer a short destination-specific suggestion",
            QUICK_REPLY_PROMPT,
        )
        self.assertIn("do not choose a length for them", QUICK_REPLY_PROMPT)

    def test_quick_reply_sends_router_context_to_llm(self):
        response = MagicMock()
        response.content = "How many days are you thinking for Lisbon?"
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=response)
        state = {
            "query": "Plan a trip to Lisbon in April",
            "destination": "Lisbon",
            "origin": "",
            "travel_dates": "April",
            "intent": {
                "intent_type": "needs_details",
                "duration_days": None,
            },
            "llm_calls": 0,
        }
        with patch("src.agents.quick_reply.get_llm", return_value=llm):
            result = asyncio.run(quick_reply(state))

        self.assertEqual(result["response_type"], "conversation")
        system_prompt, human_prompt = llm.ainvoke.await_args.args[0]
        self.assertEqual(system_prompt.content, QUICK_REPLY_PROMPT)
        self.assertIn("Intent: needs_details", human_prompt.content)
        self.assertIn("Destination: Lisbon", human_prompt.content)
        self.assertIn("Departure origin: Not set", human_prompt.content)
        self.assertIn("Trip duration (days): Not set", human_prompt.content)
        self.assertIn("Travel dates: April", human_prompt.content)


if __name__ == "__main__":
    unittest.main()
