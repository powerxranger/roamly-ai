"""Tests for preserving the existing itinerary and original interests on edits."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.itinerary import _existing_itinerary_context, plan_itinerary
from src.models.trip import Itinerary, ItineraryDay


def _itinerary() -> Itinerary:
    return Itinerary(
        duration_days=3,
        duration_rationale="Three days covers the highlights.",
        summary="A three-day Rome trip for a couple who love art, ruins, and pasta.",
        estimated_budget=(
            "Total for 2: €1,650 = flights €300 + stays €600 + food €300 "
            "+ local transport €100 + Pompeii day trip €200 + buffer €150"
        ),
        recommendations=["Book tickets early."],
        followup_suggestions=["Add a gallery day", "Try pasta in Trastevere", "Stay longer"],
        days=[
            ItineraryDay(day_number=1, title="Arrival in Rome"),
            ItineraryDay(day_number=2, title="Ancient Rome & Vatican Art"),
            ItineraryDay(day_number=3, title="Day Trip to Pompeii & Return to London"),
        ],
    )


class ExistingItineraryContextTests(unittest.TestCase):
    def test_context_includes_requests_overview_and_days(self):
        context = _existing_itinerary_context(
            [
                {
                    "day_number": 1,
                    "title": "Arrival & Pantheon",
                    "morning": "Fly from London",
                    "afternoon": "Pantheon walk",
                    "evening": "Dinner in Monti",
                },
                {
                    "day_number": 2,
                    "title": "Ancient Rome & Borghese Gallery",
                    "morning": "Colosseum",
                    "afternoon": "Borghese Gallery",
                },
            ],
            {"overview_summary": "A 3-day Rome weekend for a couple who loves art, ancient ruins, and pasta."},
            [
                "Plan a 3-day weekend in Rome from London for a couple who loves art, ancient ruins, and pasta.",
                "Add a day trip to Pompeii on Day 3.",
            ],
        )
        self.assertIn("art, ancient ruins, and pasta", context)
        self.assertIn("Add a day trip to Pompeii on Day 3.", context)
        self.assertIn("Existing overview: A 3-day Rome weekend", context)
        self.assertIn("Day 2: Ancient Rome & Borghese Gallery", context)
        self.assertIn("Borghese Gallery", context)

    def test_context_is_bounded(self):
        long_days = [
            {"day_number": index, "title": f"Day {index}", "morning": "x" * 500}
            for index in range(1, 10)
        ]
        context = _existing_itinerary_context(
            long_days, None, ["request"], max_chars=200
        )
        self.assertLessEqual(len(context), 201)
        self.assertTrue(context.endswith("…"))


class EditPreservationPromptTests(unittest.TestCase):
    def test_edit_prompt_includes_existing_itinerary_and_original_interests(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_itinerary())
        existing_days = [
            {
                "day_number": 1,
                "title": "Arrival & Pantheon",
                "morning": "Fly from London",
                "afternoon": "Pantheon walk",
                "evening": "Dinner in Monti",
            },
            {
                "day_number": 2,
                "title": "Ancient Rome & Borghese Gallery",
                "morning": "Colosseum and Forum",
                "afternoon": "Borghese Gallery",
                "evening": "Pasta in Trastevere",
            },
            {
                "day_number": 3,
                "title": "Vatican Museums & Departure",
                "morning": "Vatican Museums",
                "afternoon": "Flight home",
            },
        ]
        state = {
            "destination": "Rome",
            "origin": "London",
            "query": "Add a day trip to Pompeii on Day 3.",
            "history": [
                "Plan a 3-day weekend in Rome from London for a couple who loves art, ancient ruins, and pasta.",
                "Add a day trip to Pompeii on Day 3.",
            ],
            "intent": {
                "intent_type": "edit_itinerary",
                "duration_days": 3,
                "needs_itinerary": True,
                "refinement_summary": "Add a day trip to Pompeii on Day 3",
                "currency_code": "EUR",
                "arrival_city": "Rome",
                "return_city": "Rome",
            },
            "existing_days": existing_days,
            "itinerary_days": existing_days,
            "plan": {
                "overview_summary": "A 3-day Rome weekend for a couple who loves art, ancient ruins, and pasta.",
                "itinerary_days": existing_days,
            },
            "flights": "Direct flights from London.",
            "hotels": "Boutique stays in Rome.",
            "weather": "Mild spring weather.",
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Existing Itinerary (baseline for edits and refinements):", prompt)
        self.assertIn(
            "Plan a 3-day weekend in Rome from London for a couple who loves art, ancient ruins, and pasta.",
            prompt,
        )
        self.assertIn("Day 2: Ancient Rome & Borghese Gallery", prompt)
        self.assertIn("Borghese Gallery", prompt)
        self.assertIn(
            "preserving unaffected days and the traveler's original stated interests from the Existing Itinerary",
            prompt,
        )
        self.assertIn(
            "7b. Edits and refinements: when an Existing Itinerary is provided, treat it as the baseline.",
            prompt,
        )
        self.assertIn("adding or replacing a day must not drop another original interest", prompt)
        self.assertIn("never pair a full-day trip with an early flight", prompt)

    def test_new_trip_prompt_marks_no_prior_itinerary(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_itinerary())
        state = {
            "destination": "Rome",
            "origin": "London",
            "query": "Plan a 3-day trip to Rome",
            "intent": {
                "intent_type": "new_trip",
                "duration_days": 3,
                "needs_itinerary": True,
                "currency_code": "EUR",
            },
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Existing Itinerary (baseline for edits and refinements):", prompt)
        self.assertIn("No prior itinerary (new trip).", prompt)


if __name__ == "__main__":
    unittest.main()
