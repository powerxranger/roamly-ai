"""Contract and integration tests for essentials, weather, advice, and quick-reply prompts."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.advice import answer_question
from src.agents.essentials import research_essentials
from src.agents.prompts import (
    ADVICE_PROMPT,
    ESSENTIALS_PROMPT,
    NO_DESTINATION_ADVICE_PROMPT,
    QUICK_REPLY_PROMPT,
    WEATHER_PROMPT,
)
from src.models.trip import Advice, CashGuidance, ConnectivityGuidance, Essentials


def _complete_essentials() -> Essentials:
    return Essentials(
        country_code="JP",
        phrases=[{"local": "こんにちは", "english": "Hello"}],
        etiquette=["Do not tip."],
        souvenirs=[{"item": "Tenugui", "where_to_buy": "Asakusa"}],
        cash=CashGuidance(currency="Japanese yen (JPY)", daily_range="¥8,000 - ¥15,000"),
        connectivity=ConnectivityGuidance(
            sim_and_esim="eSIM works.",
            plugs_and_voltage="Type A/B 100V.",
            transit_card="ICOCA.",
            useful_apps=["Google Maps"],
        ),
        safety=["Watch for touts."],
        emergency=[],
    )


class RemainingPromptContractTests(unittest.TestCase):
    def test_templates_stay_compact(self):
        self.assertLessEqual(len(ESSENTIALS_PROMPT), 1500)
        self.assertLessEqual(len(WEATHER_PROMPT), 1700)
        self.assertLessEqual(len(QUICK_REPLY_PROMPT), 3000)
        self.assertLessEqual(len(ADVICE_PROMPT), 1500)
        self.assertLessEqual(len(NO_DESTINATION_ADVICE_PROMPT), 800)

    def test_templates_keep_runtime_placeholders(self):
        for placeholder in (
            "{destination}",
            "{origin}",
            "{refinement_context}",
            "{research_context}",
        ):
            self.assertIn(placeholder, ESSENTIALS_PROMPT)
        for placeholder in (
            "{destination}",
            "{travel_timeline}",
            "{data_note}",
            "{weather_data}",
        ):
            self.assertIn(placeholder, WEATHER_PROMPT)
        for placeholder in (
            "{destination}",
            "{origin}",
            "{itinerary_context}",
            "{query}",
            "{search_context}",
            "{image_rules}",
        ):
            self.assertIn(placeholder, ADVICE_PROMPT)
        self.assertIn("{query}", NO_DESTINATION_ADVICE_PROMPT)


class AdvicePromptIntegrationTests(unittest.TestCase):
    def test_advice_prompt_includes_context_search_and_image_rules(self):
        structured = MagicMock()
        structured.ainvoke = AsyncMock(
            return_value=Advice(
                answer="Try Time Out Market for a quick local-food sampler.",
                followup_suggestions=["Add a food walk to Day 2", "Find a fado night"],
                image_query="Time Out Market",
                image_kind="market",
            )
        )
        state = {
            "destination": "Lisbon",
            "origin": "New York",
            "query": "Where should we eat near the hotel?",
            "itinerary_days": [
                {"day_number": 1, "title": "Arrival & Baixa", "evening": "Dinner in Baixa"}
            ],
        }
        search = AsyncMock(return_value="Lisbon food market search snippet")
        with patch("src.agents.advice.tavily_mcp_search", new=search), patch(
            "src.agents.advice.get_structured_llm", return_value=structured
        ):
            result = asyncio.run(answer_question(state))

        prompt = structured.ainvoke.await_args.args[0][1].content
        self.assertIn("Destination: Lisbon", prompt)
        self.assertIn("Departure Origin: New York", prompt)
        self.assertIn("Day 1 (Arrival & Baixa)", prompt)
        self.assertIn("Where should we eat near the hotel?", prompt)
        self.assertIn("Lisbon food market search snippet", prompt)
        self.assertIn("image_query", prompt)
        self.assertEqual(result["answer_source"], "live_search")
        self.assertEqual(result["followup_suggestions"], ["Add a food walk to Day 2", "Find a fado night"])
        self.assertEqual(result["image_query"], "Time Out Market")
        self.assertEqual(result["image_kind"], "market")


class EssentialsRetryTests(unittest.TestCase):
    def test_retries_once_when_essentials_content_is_incomplete(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[Essentials(), _complete_essentials()])
        state = {
            "destination": "Kyoto",
            "origin": "Delhi",
            "intent": {
                "intent_type": "new_trip",
                "needs_itinerary": True,
                "refinement_summary": "Temples and food",
            },
        }
        with patch(
            "src.agents.essentials.tavily_mcp_search",
            new=AsyncMock(return_value="Official Japan police: 110."),
        ), patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertEqual(llm.ainvoke.await_count, 2)
        first_prompt = llm.ainvoke.await_args_list[0].args[0][1].content
        self.assertIn("Kyoto", first_prompt)
        self.assertIn("Delhi", first_prompt)
        self.assertIn("Temples and food", first_prompt)
        self.assertIn("Official Japan police: 110.", first_prompt)
        correction_prompt = llm.ainvoke.await_args_list[1].args[0][1].content
        self.assertIn("Correction required: return a complete essentials", correction_prompt)
        self.assertEqual(result["essentials"]["country_code"], "JP")
        self.assertEqual(result["essentials"]["source"], "live_search")
        self.assertEqual(result["llm_calls"], 2)


if __name__ == "__main__":
    unittest.main()
