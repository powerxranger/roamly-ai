"""Tests for duration realism, verified flight routes, and international advisory prompts."""

import unittest

from src.agents.prompts import QUICK_REPLY_PROMPT


class TravelRealismPromptTests(unittest.TestCase):
    def test_quick_reply_explains_short_long_haul_infeasibility(self):
        self.assertIn(
            "If the only problem is an unrealistically short duration, explain that the trip is too short for the travel time and state a realistic minimum number of days",
            QUICK_REPLY_PROMPT,
        )
        self.assertIn(
            "check visa eligibility and government travel advisories before booking",
            QUICK_REPLY_PROMPT,
        )

if __name__ == "__main__":
    unittest.main()
