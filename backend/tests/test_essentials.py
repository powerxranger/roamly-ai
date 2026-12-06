"""Tests for destination essentials and live emergency grounding."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.itinerary import _essentials_dict, plan_itinerary
from src.models.trip import Essentials, Itinerary
from src.utils.plan_builder import build_trip_plan


class TestEssentialsModel(unittest.TestCase):
    def test_model_accepts_grounded_emergency_contacts(self):
        essentials = Essentials(
            country_code="fr",
            emergency=[
                {
                    "label": "Police",
                    "number": "17",
                    "source": "https://www.service-public.fr",
                }
            ],
            emergency_note="Confirm locally on arrival.",
        )

        self.assertEqual(essentials.country_code, "FR")
        self.assertEqual(essentials.emergency[0].number, "17")
        self.assertEqual(essentials.emergency[0].source, "https://www.service-public.fr")

    def test_none_lists_are_coerced(self):
        essentials = Essentials(phrases=None, etiquette=None, souvenirs=None, emergency=None)

        self.assertEqual(essentials.phrases, [])
        self.assertEqual(essentials.etiquette, [])
        self.assertEqual(essentials.souvenirs, [])
        self.assertEqual(essentials.emergency, [])

    def test_itinerary_model_defaults_essentials(self):
        itinerary = Itinerary()

        self.assertEqual(itinerary.essentials.country_code, "")
        self.assertEqual(itinerary.essentials.emergency, [])


class TestEssentialsAssembly(unittest.TestCase):
    def test_build_trip_plan_includes_essentials(self):
        plan = build_trip_plan(
            destination="Tokyo, Japan",
            overview_summary="A trip to Tokyo.",
            essentials={
                "country_code": "JP",
                "phrases": [{"local": "ありがとう", "english": "Thank you"}],
                "etiquette": ["Do not tip."],
                "souvenirs": [{"item": "Tenugui", "where_to_buy": "Asakusa"}],
                "cash": {
                    "currency": "Japanese yen (JPY)",
                    "daily_range": "¥8,000 - ¥12,000",
                },
                "emergency": [
                    {
                        "label": "Police",
                        "number": "110",
                        "source": "https://www.npa.go.jp",
                    }
                ],
                "emergency_note": "Confirm locally on arrival.",
            },
        )

        self.assertEqual(plan["essentials"]["country_code"], "JP")
        self.assertEqual(plan["essentials"]["phrases"][0]["english"], "Thank you")
        self.assertEqual(plan["essentials"]["emergency"][0]["number"], "110")
        self.assertEqual(
            plan["essentials"]["emergency"][0]["source"],
            "https://www.npa.go.jp",
        )

    def test_old_plan_without_essentials_stays_valid(self):
        plan = build_trip_plan(
            destination="Paris",
            overview_summary="A trip to Paris.",
        )

        self.assertIsNone(plan["essentials"])

    def test_essentials_dict_returns_none_when_empty(self):
        self.assertIsNone(_essentials_dict(None))
        self.assertIsNone(_essentials_dict(Essentials()))

    def test_essentials_dict_keeps_emergency_only_payloads(self):
        payload = _essentials_dict(
            Essentials(
                emergency=[{"label": "Police", "number": "110"}],
                emergency_note="Confirm locally.",
            )
        )

        self.assertEqual(payload["emergency"][0]["number"], "110")


class TestEmergencyGrounding(unittest.TestCase):
    def test_itinerary_prompt_receives_live_emergency_context(self):
        generated = Itinerary(
            destination="Kyoto",
            summary="A two-day Kyoto plan.",
            essentials=Essentials(
                country_code="JP",
                emergency=[
                    {
                        "label": "Police",
                        "number": "110",
                        "source": "https://www.npa.go.jp",
                    }
                ],
                emergency_note="Confirm locally on arrival.",
            ),
            days=[],
        )
        chain = MagicMock()
        chain.ainvoke = AsyncMock(return_value=generated)
        search = AsyncMock(return_value="Official Japan police: 110. Fire and ambulance: 119.")

        state = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "intent": {"needs_itinerary": True, "duration_days": 2},
            "llm_calls": 0,
        }

        with patch("src.agents.itinerary.tavily_mcp_search", new=search), \
             patch("src.agents.itinerary.get_structured_llm", return_value=chain):
            result = asyncio.run(plan_itinerary(state))

        search.assert_awaited_once()
        prompt = chain.ainvoke.await_args.args[0][1].content
        self.assertIn("Official Japan police: 110", prompt)
        self.assertEqual(result["essentials"]["emergency"][0]["number"], "110")
        self.assertEqual(
            result["essentials"]["emergency"][0]["source"],
            "https://www.npa.go.jp",
        )

    def test_ungrounded_emergency_numbers_are_dropped(self):
        generated = Itinerary(
            destination="Kyoto",
            summary="A two-day Kyoto plan.",
            essentials=Essentials(
                emergency=[
                    {
                        "label": "Police",
                        "number": "999",
                        "source": "https://example.com",
                    }
                ],
                emergency_note="",
            ),
            days=[],
        )
        chain = MagicMock()
        chain.ainvoke = AsyncMock(return_value=generated)
        search = AsyncMock(return_value="Official Japan police: 110. Fire and ambulance: 119.")

        state = {
            "destination": "Kyoto",
            "intent": {"needs_itinerary": True},
            "llm_calls": 0,
        }

        with patch("src.agents.itinerary.tavily_mcp_search", new=search), \
             patch("src.agents.itinerary.get_structured_llm", return_value=chain):
            result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["essentials"]["emergency"], [])
        self.assertIn("could not be verified", result["essentials"]["emergency_note"])

    def test_itinerary_survives_search_failure_and_keeps_model_fallback(self):
        generated = Itinerary(
            destination="Kyoto",
            summary="A two-day Kyoto plan.",
            essentials=Essentials(
                emergency=[],
                emergency_note="Emergency numbers could not be verified; confirm locally.",
            ),
            days=[],
        )
        chain = MagicMock()
        chain.ainvoke = AsyncMock(return_value=generated)
        search = AsyncMock(side_effect=RuntimeError("search offline"))

        state = {
            "destination": "Kyoto",
            "intent": {"needs_itinerary": True},
            "llm_calls": 0,
        }

        with patch("src.agents.itinerary.tavily_mcp_search", new=search), \
             patch("src.agents.itinerary.get_structured_llm", return_value=chain):
            result = asyncio.run(plan_itinerary(state))

        prompt = chain.ainvoke.await_args.args[0][1].content
        self.assertIn("No live emergency-contact data", prompt)
        self.assertEqual(result["essentials"]["emergency"], [])
        self.assertIn("Confirm them locally", result["essentials"]["emergency_note"])


class TestEssentialsPreservation(unittest.TestCase):
    def test_component_update_preserves_essentials(self):
        state = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "intent": {"needs_itinerary": False},
            "itinerary_days": [
                {
                    "day_number": 1,
                    "title": "Arrival",
                    "morning": "Train to Kyoto",
                }
            ],
            "plan": {
                "overview_summary": "Kyoto plan.",
                "essentials": {
                    "country_code": "JP",
                    "phrases": [{"local": "こんにちは", "english": "Hello"}],
                    "etiquette": ["Bow slightly when greeting."],
                    "souvenirs": [],
                    "cash": {"currency": "Japanese yen (JPY)"},
                    "emergency": [{"label": "Police", "number": "110"}],
                    "emergency_note": "Confirm locally.",
                },
            },
            "llm_calls": 0,
        }

        result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(result["essentials"]["phrases"][0]["english"], "Hello")
        self.assertEqual(result["essentials"]["emergency"][0]["number"], "110")


if __name__ == "__main__":
    unittest.main()
