"""Tests for the parallel essentials research step."""

import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.essentials import _has_emergency_signal, research_essentials
from src.agents.itinerary import plan_itinerary
from src.graph.workflow import finalize_plan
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
    def setUp(self):
        # Keep each test independent of the persistent essentials cache.
        self._get_cached = patch(
            "src.agents.essentials.get_cached_essentials",
            new=AsyncMock(return_value=None),
        )
        self._set_cached = patch(
            "src.agents.essentials.set_cached_essentials",
            new=AsyncMock(return_value=None),
        )
        self._get_cached.start()
        self._set_cached.start()
        self.addCleanup(self._get_cached.stop)
        self.addCleanup(self._set_cached.stop)

    def test_single_combined_search_grounds_emergency_contacts(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_essentials_payload())
        search_calls: list[tuple[str, dict]] = []

        async def fake_search(query: str, **options) -> str:
            search_calls.append((query, options))
            return (
                "Phrases, etiquette, cash, SIM, transit card, safety tips. "
                "Official Japan police: 110. Fire and ambulance: 119."
            )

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

        self.assertEqual(len(search_calls), 1)
        query, options = search_calls[0]
        self.assertIn("Kyoto", query)
        self.assertIn("phrases", query)
        self.assertIn("emergency", query)
        self.assertEqual(options.get("search_depth"), "fast")
        data = result["essentials_data"]
        self.assertEqual(data["connectivity"]["transit_card"], "ICOCA card.")
        self.assertEqual([contact["number"] for contact in data["emergency"]], ["110"])
        self.assertEqual(
            data["researched_on"],
            datetime.now(timezone.utc).date().isoformat(),
        )
        self.assertEqual(result["llm_calls"], 1)
        prompt_text = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Official Japan police: 110", prompt_text)
        self.assertIn("Live Destination Research:", prompt_text)

    def test_falls_back_to_emergency_search_without_signal(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_essentials_payload())
        search_calls: list[tuple[str, dict]] = []

        async def fake_search(query: str, **options) -> str:
            search_calls.append((query, options))
            if query.startswith("official emergency phone numbers"):
                return "Official Japan police: 110. Fire and ambulance: 119."
            return "Phrases, etiquette, cash, SIM, transit card, safety tips."

        state = {
            "destination": "Kyoto",
            "intent": {"needs_itinerary": True},
        }

        with patch("src.agents.essentials.tavily_mcp_search", new=fake_search), \
             patch("src.agents.essentials.get_structured_llm", return_value=llm):
            result = asyncio.run(research_essentials(state))

        self.assertEqual(len(search_calls), 2)
        self.assertTrue(
            search_calls[0][0].startswith("Kyoto travel phrases")
        )
        self.assertTrue(
            search_calls[1][0].startswith(
                "official emergency phone numbers Kyoto"
            )
        )
        self.assertTrue(
            all(options.get("search_depth") == "fast" for _, options in search_calls)
        )
        prompt_text = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Emergency contact search:", prompt_text)
        self.assertIn("Official Japan police: 110", prompt_text)
        self.assertEqual(
            [contact["number"] for contact in result["essentials_data"]["emergency"]],
            ["110"],
        )

    def test_emergency_signal_detection(self):
        self.assertFalse(_has_emergency_signal(""))
        self.assertFalse(_has_emergency_signal("Phrases, etiquette, cash and SIM tips."))
        self.assertTrue(_has_emergency_signal("Contact the tourist police office."))
        self.assertTrue(_has_emergency_signal("Dial 112 for urgent help."))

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


class TestEssentialsCacheBehaviour(unittest.TestCase):
    def test_cache_hit_skips_searches_and_synthesis(self):
        cached = {
            "country_code": "JP",
            "phrases": [{"local": "こんにちは", "english": "Hello"}],
            "researched_on": "2026-12-01",
        }
        search = AsyncMock()
        llm = MagicMock()

        with patch(
            "src.agents.essentials.get_cached_essentials",
            new=AsyncMock(return_value=cached),
        ) as get_cached, patch(
            "src.agents.essentials.set_cached_essentials", new=AsyncMock()
        ) as set_cached, patch(
            "src.agents.essentials.tavily_mcp_search", new=search
        ), patch(
            "src.agents.essentials.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(
                research_essentials(
                    {"destination": "Kyoto", "intent": {"needs_itinerary": True}}
                )
            )

        self.assertEqual(result["essentials_data"], cached)
        self.assertEqual(result["llm_calls"], 0)
        get_cached.assert_awaited_once_with("Kyoto")
        search.assert_not_awaited()
        llm.ainvoke.assert_not_called()
        set_cached.assert_not_awaited()

    def test_cache_miss_stores_generated_block(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_essentials_payload())

        async def fake_search(query: str, **options) -> str:
            return (
                "Phrases, etiquette, cash, SIM, transit card, safety tips. "
                "Official Japan police: 110. Fire and ambulance: 119."
            )

        set_cached = AsyncMock()
        with patch(
            "src.agents.essentials.get_cached_essentials",
            new=AsyncMock(return_value=None),
        ), patch(
            "src.agents.essentials.set_cached_essentials", new=set_cached
        ), patch(
            "src.agents.essentials.tavily_mcp_search", new=fake_search
        ), patch(
            "src.agents.essentials.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(
                research_essentials(
                    {
                        "destination": "Kyoto",
                        "origin": "Delhi",
                        "intent": {"needs_itinerary": True},
                    }
                )
            )

        self.assertEqual(result["essentials_data"]["country_code"], "JP")
        self.assertEqual(result["llm_calls"], 1)
        set_cached.assert_awaited_once()
        args, _kwargs = set_cached.await_args
        self.assertEqual(args[0], "Kyoto")
        self.assertEqual(args[1]["country_code"], "JP")
        self.assertEqual(
            args[1]["researched_on"],
            datetime.now(timezone.utc).date().isoformat(),
        )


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

    def test_finalize_attaches_parallel_essentials_to_plan(self):
        essentials = {
            "phrases": [{"local": "こんにちは", "english": "Hello"}],
            "connectivity": {"transit_card": "ICOCA"},
        }
        plan = {"destination_title": "Kyoto", "essentials": None}

        result = asyncio.run(
            finalize_plan(
                {
                    "plan": plan,
                    "essentials_data": essentials,
                    "intent": {"intent_type": "new_trip"},
                }
            )
        )

        self.assertEqual(result["plan"]["essentials"], essentials)
        self.assertEqual(result["essentials"], essentials)

    def test_finalize_preserves_existing_essentials_on_component_edit(self):
        existing = {"phrases": [{"local": "こんにちは", "english": "Hello"}]}
        plan = {"destination_title": "Kyoto", "essentials": existing}

        result = asyncio.run(
            finalize_plan(
                {
                    "plan": plan,
                    "essentials": existing,
                    "essentials_data": None,
                    "intent": {"intent_type": "change_hotels"},
                }
            )
        )

        self.assertEqual(result["plan"]["essentials"], existing)
        self.assertEqual(result["essentials"], existing)

    def test_finalize_without_plan_is_a_noop(self):
        result = asyncio.run(finalize_plan({"essentials_data": {"phrases": []}}))

        self.assertEqual(result, {})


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
