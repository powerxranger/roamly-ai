"""Tests for rebuilding visible transcripts from graph state."""

import unittest

from langchain_core.messages import AIMessage, HumanMessage

from src.db.transcript import build_transcript


class TranscriptTests(unittest.TestCase):
    def test_keeps_real_turns_and_filters_internal_status(self):
        messages = [
            HumanMessage(content="Plan a trip to Boston"),
            AIMessage(content="Where are you travelling from?"),
            HumanMessage(content="From Delhi, 4 days"),
            AIMessage(content="Flight recommendations generated"),
            AIMessage(content="Hotel recommendations generated."),
            AIMessage(content="Weather intelligence fetched via OpenWeather API"),
            AIMessage(content="Here is your Boston plan."),
            HumanMessage(content="What is the weather?"),
            AIMessage(content="Sunny."),
        ]
        plan = {"destination_title": "Boston"}

        turns = build_transcript(messages, plan, "Here is your Boston plan.")

        self.assertEqual(
            [turn["role"] for turn in turns],
            ["user", "assistant", "user", "assistant", "user", "assistant"],
        )
        self.assertEqual(
            [turn["content"] for turn in turns],
            [
                "Plan a trip to Boston",
                "Where are you travelling from?",
                "From Delhi, 4 days",
                "Here is your Boston plan.",
                "What is the weather?",
                "Sunny.",
            ],
        )

        self.assertEqual(turns[1]["response_type"], "conversation")
        self.assertNotIn("plan", turns[1])
        self.assertEqual(turns[3]["response_type"], "plan")
        self.assertEqual(turns[3]["plan"], plan)
        self.assertEqual(turns[5]["response_type"], "conversation")

    def test_attaches_plan_to_last_assistant_when_answer_does_not_match(self):
        messages = [
            HumanMessage(content="Plan Kyoto"),
            AIMessage(content="Here is a plan."),
        ]

        turns = build_transcript(messages, {"destination_title": "Kyoto"}, None)

        self.assertEqual(turns[1]["response_type"], "plan")
        self.assertEqual(turns[1]["plan"]["destination_title"], "Kyoto")
