"""Tests for tailored clarifying questions when trip length is missing."""

import unittest

from src.agents.prompts import ROUTER_PROMPT
from src.agents.quick_reply import QUICK_REPLY_PROMPT


class TailoredDurationQuestionTests(unittest.TestCase):
    def test_router_prompt_removes_canned_example_and_asks_contextually(self):
        self.assertNotIn("Most travelers give a single city 3-5 days", ROUTER_PROMPT)
        self.assertNotIn("3-5 days", ROUTER_PROMPT)
        self.assertNotIn("Quetta", ROUTER_PROMPT)
        self.assertIn(
            "ask one specific question about how many days they plan to stay, tailored to what is already known",
            ROUTER_PROMPT,
        )
        self.assertIn("'How many days are you thinking?'", ROUTER_PROMPT)
        self.assertIn("'How many days total for the cities on your route?'", ROUTER_PROMPT)
        self.assertIn(
            "Never use the same generic one-size-fits-all duration range in every reply.",
            ROUTER_PROMPT,
        )
        self.assertIn("short destination- or route-specific suggestion (not a universal range)", ROUTER_PROMPT)
        self.assertIn("Never pick a length for them.", ROUTER_PROMPT)

    def test_quick_reply_prompt_avoids_canned_duration_line(self):
        self.assertIn(
            "Ask one specific question about how many days they plan to stay, tailored to what is already known",
            QUICK_REPLY_PROMPT,
        )
        self.assertIn("avoid a generic one-size-fits-all duration range", QUICK_REPLY_PROMPT)
        self.assertNotIn("3-5 days", QUICK_REPLY_PROMPT)
        self.assertIn(
            "If they seem flexible or ask for guidance, you may offer a short destination-specific suggestion",
            QUICK_REPLY_PROMPT,
        )
        self.assertIn("do not choose a length for them", QUICK_REPLY_PROMPT)


if __name__ == "__main__":
    unittest.main()
