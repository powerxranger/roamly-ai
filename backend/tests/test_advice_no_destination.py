"""Advice must never invent a destination when none is established."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage

from src.agents.advice import answer_question
from src.models.trip import Advice


def _llm_returning(answer: str):
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=Advice(answer=answer, followup_suggestions=[]))
    return llm


class AdviceMissingDestinationTests(unittest.TestCase):
    def test_no_destination_skips_search_and_uses_plain_text_prompt(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=AIMessage(content="Tell me which city you are visiting.")
        )
        search = AsyncMock(return_value="Istanbul markets")
        structured = MagicMock()
        with patch("src.agents.advice.tavily_mcp_search", new=search), patch(
            "src.agents.advice.get_llm", return_value=llm
        ), patch(
            "src.agents.advice.get_structured_llm", new=structured
        ):
            result = asyncio.run(
                answer_question(
                    {
                        "destination": "",
                        "query": "What are the best local markets to visit in the destination?",
                    }
                )
            )

        search.assert_not_awaited()
        structured.assert_not_called()
        messages = llm.ainvoke.await_args.args[0]
        system_text = messages[0].content
        human_text = messages[1].content
        self.assertIn("No destination is set yet", system_text)
        self.assertIn("never guess or invent", system_text)
        self.assertIn("has not set a destination", human_text)
        self.assertIn(
            "What are the best local markets to visit in the destination?",
            human_text,
        )
        self.assertNotIn("Istanbul", human_text)
        self.assertEqual(result["response_type"], "conversation")
        self.assertEqual(result["messages"][0].content, "Tell me which city you are visiting.")
        self.assertEqual(result["followup_suggestions"], [])
        self.assertIsNone(result["image_query"])
        self.assertEqual(result["image_kind"], "none")

    def test_established_destination_still_searches(self):
        llm = _llm_returning("Try Tsukiji Outer Market.")
        search = AsyncMock(return_value="Tokyo markets")
        with patch("src.agents.advice.tavily_mcp_search", new=search), patch(
            "src.agents.advice.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(
                answer_question(
                    {
                        "destination": "Tokyo",
                        "query": "What are the best local markets?",
                    }
                )
            )

        search.assert_awaited_once()
        self.assertIn("Tokyo", search.await_args.args[0])
        messages = llm.ainvoke.await_args.args[0]
        self.assertIn("Tokyo", messages[0].content)
        self.assertEqual(result["messages"][0].content, "Try Tsukiji Outer Market.")


if __name__ == "__main__":
    unittest.main()
