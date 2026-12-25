"""Tests for the parallel essentials research step."""

import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.essentials import research_essentials
from src.agents.itinerary import plan_itinerary
from src.agents.synthesize import synthesize_plan
from src.models.trip import Essentials, Itinerary
from src.utils.plan_builder import build_trip_plan


def _essentials_payload() -> Essentials:
    return Essentials(
        country_code="jp",
        phrases=[
            {
                "local": "こんにちは",
                "english": "Hello",
                "pronunciation": "kon-nee-chee-wah",
            }
        ],
        etiquette=["Do not tip."],
        souvenirs=[{"item": "Tenugui", "where_to_buy": "Asakusa"}],
        cash={"currency": "Japanese yen (JPY)", "daily_range": "¥8,000 - ¥15,000"},
        connectivity={
            "sim_and_esim": "An eSIM works; SIMs are sold at the airport.",
            "plugs_and_voltage": "Type A/B plugs at 100V.",
            "transit_card": "ICOCA card.",
            "useful_apps": ["Google Maps", "Japan Travel"],
        },
        safety=["Ignore touts near busy nightlife districts."],
        emergency=[
            {
                "label": "Police",
                "number": "110",
                "source": "https://www.npa.go.jp",
            },
            {
                "label": "Ungrounded",
                "number": "999",
                "source": "https://example.com",
            },
        ],
        emergency_note="",
    )


class TestEssentialsModel(unittest.TestCase):
    def test_new_fields_are_typed(self):
        model = _essentials_payload()

        self.assertEqual(model.country_code, "JP")
        self.assertEqual(model.connectivity.transit_card, "ICOCA card.")
        self.assertEqual(model.connectivity.useful_apps, ["Google Maps", "Japan Travel"])
        self.assertEqual(len(model.safety), 1)

    def test_none_lists_are_coerced(self):
        model = Essentials(
            connectivity={"useful_apps": None},
            safety=None,
            emergency=None,
        )

        self.assertEqual(model.connectivity.useful_apps, [])
        self.assertEqual(model.safety, [])
        self.assertEqual(model.emergency, [])

    def test_null_guidance_objects_are_coerced(self):
        model = Essentials(cash=None, connectivity=None)

        self.assertEqual(model.connectivity.useful_apps, [])
        self.assertEqual(model.cash.notes, [])


class TestResearchEssentials(unittest.TestCase):
    def test_researches_and_grounds_emergency_contacts(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_essentials_payload())
        search_calls: list[tuple[str, dict]] = []

        async def fake_search(query: str, **options) -> str:
            search_calls.append((query, options))
            if "emergency" in query:
                return "Official Japan police: 110. Fire and ambulance: 119."
            return "Phrases, etiquette, cash, SIM, transit card, safety tips."

        state = {
            "destination": "Kyoto",
            "origin": "Delhi",
            "intent": {
                "needs_itinerary": True,
                "refinement_summary": "Temples and food",
            },
        }

        with patch("src.agents.essentials.tavily_mcp_search", new=fake_search), \
             patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertEqual(len(search_calls), 2)
        self.assertTrue(
            all(options.get("search_depth") == "fast" for _, options in search_calls)
        )
        data = result["essentials_data"]
        self.assertEqual(data["connectivity"]["transit_card"], "ICOCA card.")
        self.assertEqual([contact["number"] for contact in data["emergency"]], ["110"])
        self.assertEqual(
            data["researched_on"],
            datetime.now(timezone.utc).date().isoformat(),
        )
        self.assertEqual(result["llm_calls"], 1)

    def test_skips_component_only_edits(self):
        state = {"destination": "Kyoto", "intent": {"needs_itinerary": False}}

        with patch("src.agents.essentials.tavily_mcp_search", new=AsyncMock()) as search, \
             patch("src.agents.essentials.get_structured_llm") as llm:
            result = asyncio.run(research_essentials(state))

        self.assertEqual(result, {})
        search.assert_not_awaited()
        llm.assert_not_called()

    def test_survives_search_failure(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_essentials_payload())

        async def failing_search(query: str, **options) -> str:
            raise RuntimeError("search offline")

        state = {"destination": "Kyoto", "intent": {"needs_itinerary": True}}

        with patch("src.agents.essentials.tavily_mcp_search", new=failing_search), \
             patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertEqual(result["essentials_data"]["emergency"], [])
        self.assertIn(
            "could not be verified",
            result["essentials_data"]["emergency_note"],
        )

    def test_edit_itinerary_reuses_existing_essentials(self):
        existing = {
            "phrases": [{"local": "こんにちは", "english": "Hello"}],
            "connectivity": {"transit_card": "ICOCA"},
        }

        state = {
            "destination": "Kyoto",
            "intent": {"intent_type": "edit_itinerary", "needs_itinerary": True},
            "plan": {"essentials": existing},
        }

        with patch("src.agents.essentials.tavily_mcp_search", new=AsyncMock()) as search, \
             patch("src.agents.essentials.get_structured_llm") as llm:
            result = asyncio.run(research_essentials(state))

        self.assertEqual(result, {"essentials_data": existing})
        search.assert_not_awaited()
        llm.assert_not_called()

    def test_legacy_edit_without_essentials_researches_once(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_essentials_payload())

        async def fake_search(query: str, **options) -> str:
            return "Travel practical guidance and official emergency numbers: 110, 119."

        state = {
            "destination": "Kyoto",
            "intent": {"intent_type": "edit_itinerary", "needs_itinerary": True},
        }

        with patch("src.agents.essentials.tavily_mcp_search", new=fake_search), \
             patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertIn("essentials_data", result)
        self.assertEqual(result["llm_calls"], 1)

    def test_returns_empty_when_llm_fails_without_existing(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=RuntimeError("LLM offline"))

        state = {
            "destination": "Kyoto",
            "intent": {"intent_type": "new_trip", "needs_itinerary": True},
        }

        with patch("src.agents.essentials.tavily_mcp_search", new=AsyncMock(return_value="")), \
             patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertEqual(result, {"essentials_data": None})

    def test_new_trip_failure_does_not_reuse_old_essentials(self):
        old = {"phrases": [{"local": "Bonjour", "english": "Hello"}]}
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=RuntimeError("LLM offline"))
        state = {
            "destination": "Kyoto",
            "intent": {"intent_type": "new_trip", "needs_itinerary": True},
            "essentials_data": old,
        }

        with patch("src.agents.essentials.tavily_mcp_search", new=AsyncMock(return_value="")), \
             patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertIsNone(result["essentials_data"])


class TestEssentialsAssembly(unittest.TestCase):
    def test_build_trip_plan_includes_essentials(self):
        plan = build_trip_plan(
            destination="Tokyo, Japan",
            overview_summary="A trip to Tokyo.",
            essentials={
                "country_code": "JP",
                "phrases": [{"local": "ありがとう", "english": "Thank you"}],
                "connectivity": {"transit_card": "Suica"},
                "safety": ["Carry cash for small shops."],
                "emergency": [
                    {
                        "label": "Police",
                        "number": "110",
                        "source": "https://www.npa.go.jp",
                    }
                ],
                "researched_on": "2026-12-13",
            },
        )

        self.assertEqual(plan["essentials"]["connectivity"]["transit_card"], "Suica")
        self.assertEqual(plan["essentials"]["safety"], ["Carry cash for small shops."])
        self.assertEqual(plan["essentials"]["researched_on"], "2026-12-13")

    def test_old_plan_without_essentials_stays_valid(self):
        plan = build_trip_plan(
            destination="Paris",
            overview_summary="A trip to Paris.",
        )

        self.assertIsNone(plan["essentials"])

    def test_synthesize_attaches_parallel_essentials_and_keeps_answer_last(self):
        from langchain_core.messages import AIMessage

        essentials = {
            "phrases": [{"local": "こんにちは", "english": "Hello"}],
            "connectivity": {"transit_card": "ICOCA"},
        }
        itinerary_result = {
            "destination": "Kyoto",
            "plan": {"destination_title": "Kyoto", "essentials": None},
            "essentials": None,
            "response_type": "plan",
            "messages": [AIMessage(content="Trip Summary answer")],
            "llm_calls": 1,
        }
        essentials_result = {
            "essentials_data": essentials,
            "messages": [AIMessage(content="Destination essentials researched")],
            "llm_calls": 1,
        }

        with patch(
            "src.agents.synthesize.plan_itinerary",
            new=AsyncMock(return_value=itinerary_result),
        ), patch(
            "src.agents.synthesize.research_essentials",
            new=AsyncMock(return_value=essentials_result),
        ):
            result = asyncio.run(synthesize_plan({"destination": "Kyoto"}))

        self.assertEqual(result["plan"]["essentials"], essentials)
        self.assertEqual(result["essentials"], essentials)
        self.assertEqual(result["essentials_data"], essentials)
        self.assertEqual(result["messages"][-1].content, "Trip Summary answer")
        self.assertEqual(result["llm_calls"], 2)

    def test_synthesize_without_essentials_keeps_plan_essentials(self):
        from langchain_core.messages import AIMessage

        existing = {"phrases": [{"local": "こんにちは", "english": "Hello"}]}
        itinerary_result = {
            "plan": {"destination_title": "Kyoto", "essentials": existing},
            "essentials": existing,
            "response_type": "plan",
            "messages": [AIMessage(content="Updated plan")],
            "llm_calls": 1,
        }

        with patch(
            "src.agents.synthesize.plan_itinerary",
            new=AsyncMock(return_value=itinerary_result),
        ), patch(
            "src.agents.synthesize.research_essentials",
            new=AsyncMock(return_value={}),
        ):
            result = asyncio.run(synthesize_plan({"destination": "Kyoto"}))

        self.assertEqual(result["plan"]["essentials"], existing)
        self.assertEqual(result["essentials"], existing)
        self.assertEqual(result["llm_calls"], 1)
        self.assertEqual(result["messages"][-1].content, "Updated plan")


class TestItineraryUsesEssentials(unittest.TestCase):
    def test_itinerary_attaches_essentials_from_state(self):
        mock_plan = Itinerary(
            destination="Kyoto",
            summary="A two-day Kyoto plan.",
            days=[],
        )
        chain = MagicMock()
        chain.ainvoke = AsyncMock(return_value=mock_plan)
        essentials = {
            "country_code": "JP",
            "phrases": [{"local": "こんにちは", "english": "Hello"}],
            "connectivity": {"transit_card": "ICOCA"},
            "safety": ["Carry cash."],
            "emergency": [{"label": "Police", "number": "110"}],
        }
        state = {
            "destination": "Kyoto",
            "intent": {"needs_itinerary": True, "duration_days": 2},
            "essentials_data": essentials,
            "llm_calls": 0,
        }

        with patch("src.agents.itinerary.get_structured_llm", return_value=chain):
            result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["plan"]["essentials"]["phrases"][0]["english"], "Hello")
        self.assertEqual(
            result["plan"]["essentials"]["connectivity"]["transit_card"],
            "ICOCA",
        )
        self.assertEqual(result["plan"]["essentials"]["safety"], ["Carry cash."])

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
                    "connectivity": {"transit_card": "ICOCA"},
                    "safety": ["Carry cash."],
                    "emergency": [{"label": "Police", "number": "110"}],
                },
            },
            "llm_calls": 0,
        }

        result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(result["plan"]["essentials"]["phrases"][0]["english"], "Hello")
        self.assertEqual(
            result["plan"]["essentials"]["connectivity"]["transit_card"],
            "ICOCA",
        )


if __name__ == "__main__":
    unittest.main()
