"""Tests for destination essentials and curated emergency contacts."""

import asyncio
import unittest

from src.agents.itinerary import _finalize_essentials, plan_itinerary
from src.models.trip import Essentials, Itinerary
from src.utils.emergency import (
    EMERGENCY_NOTE,
    UNKNOWN_COUNTRY_NOTE,
    emergency_for_country,
    normalize_country_code,
)
from src.utils.plan_builder import build_trip_plan


class TestEmergencyLookup(unittest.TestCase):
    def test_known_country_returns_curated_numbers(self):
        contacts, note = emergency_for_country("JP")

        numbers = {contact.number for contact in contacts}
        self.assertIn("110", numbers)
        self.assertIn("119", numbers)
        self.assertEqual(note, EMERGENCY_NOTE)

    def test_unknown_country_returns_no_numbers_and_a_warning(self):
        contacts, note = emergency_for_country("ZZ")

        self.assertEqual(contacts, [])
        self.assertEqual(note, UNKNOWN_COUNTRY_NOTE)

    def test_country_code_is_normalized(self):
        self.assertEqual(normalize_country_code(" jp "), "JP")
        self.assertEqual(normalize_country_code(None), "")

    def test_country_name_is_resolved(self):
        contacts, _ = emergency_for_country("Japan")

        self.assertIn("110", {contact.number for contact in contacts})


class TestEssentialsAssembly(unittest.TestCase):
    def test_finalize_essentials_attaches_curated_contacts(self):
        draft = Essentials(
            country_code="fr",
            phrases=[{"local": "Bonjour", "english": "Hello", "pronunciation": "bon-zhoor"}],
            etiquette=["Say bonjour when entering a shop."],
            souvenirs=[{"item": "Macarons", "where_to_buy": "Ladurée", "note": "A classic gift."}],
            cash={
                "currency": "Euro (EUR)",
                "daily_range": "€40 - €70",
                "card_acceptance": "Cards work almost everywhere.",
                "notes": ["Carry a few euros for markets."],
            },
        )

        final = _finalize_essentials(draft)

        self.assertEqual(final["country_code"], "FR")
        self.assertEqual(final["phrases"][0]["local"], "Bonjour")
        self.assertIn("17", {contact["number"] for contact in final["emergency"]})
        self.assertEqual(final["emergency_note"], EMERGENCY_NOTE)

    def test_finalize_essentials_skips_empty_generation(self):
        self.assertIsNone(_finalize_essentials(Essentials()))
        self.assertIsNone(_finalize_essentials(None))

    def test_build_trip_plan_includes_essentials(self):
        plan = build_trip_plan(
            destination="Tokyo, Japan",
            overview_summary="A trip to Tokyo.",
            essentials={
                "country_code": "JP",
                "phrases": [{"local": "ありがとう", "english": "Thank you"}],
                "etiquette": ["Do not tip."],
                "souvenirs": [{"item": "Tenugui", "where_to_buy": "Asakusa"}],
                "cash": {"currency": "Japanese yen (JPY)", "daily_range": "¥8,000 - ¥12,000"},
                "emergency": [{"label": "Police", "number": "110"}],
                "emergency_note": "Confirm locally.",
            },
        )

        self.assertEqual(plan["essentials"]["country_code"], "JP")
        self.assertEqual(plan["essentials"]["phrases"][0]["english"], "Thank you")
        self.assertEqual(plan["essentials"]["emergency"][0]["number"], "110")

    def test_old_plan_without_essentials_stays_valid(self):
        plan = build_trip_plan(
            destination="Paris",
            overview_summary="A trip to Paris.",
        )

        self.assertIsNone(plan["essentials"])

    def test_itinerary_model_defaults_essentials(self):
        itinerary = Itinerary()

        self.assertEqual(itinerary.essentials.country_code, "")
        self.assertEqual(itinerary.essentials.phrases, [])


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
                },
            },
            "llm_calls": 0,
        }

        result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(result["essentials"]["phrases"][0]["english"], "Hello")
        self.assertIn("110", {contact["number"] for contact in result["essentials"]["emergency"]})


if __name__ == "__main__":
    unittest.main()
