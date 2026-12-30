"""Behavior tests for itinerary prompt constraints and deterministic validation."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.itinerary import (
    _day_schedule_issue,
    _itinerary_constraints_text,
    _overnight_schedule_text,
    plan_itinerary,
)
from src.agents.prompts import ADVICE_PROMPT, IMAGE_INTENT_RULES, ITINERARY_PROMPT
from src.models.trip import Itinerary, ItineraryDay


class ItineraryConstraintsTests(unittest.TestCase):
    def test_constraints_include_days_nights_route_currency_budget_and_preferences(self):
        text = _itinerary_constraints_text(
            days=6,
            origin="New York",
            currency_rule_text="Quote every price in USD ($). Never mix currencies within the plan.",
            route_text="The trip starts in Rome and the traveler flies home from Florence.",
            budget_note="Traveler budget cap: $3,000 total for the whole party.",
            stay_style="mid_range",
            traveler_count=2,
            one_way=False,
            overnight_bases="Rome (3 nights) -> Florence (2 nights); total 5 nights.",
        )
        self.assertIn("Duration: 6 days / 5 nights", text)
        self.assertIn("Day 1 through Day 6", text)
        self.assertIn("Departure origin: New York", text)
        self.assertIn("Route Constraint: The trip starts in Rome", text)
        self.assertIn("Currency Rule: Quote every price in USD ($).", text)
        self.assertIn("Traveler budget cap: $3,000 total for the whole party.", text)
        self.assertIn("Travelers: 2", text)
        self.assertIn("Stay style: mid_range", text)
        self.assertIn("Trip type: Round trip", text)
        self.assertIn("Authoritative Overnight Bases: Rome (3 nights)", text)
        self.assertNotIn("Overnight Schedule", text)

    def test_constraints_handle_one_way_and_missing_budget_or_bases(self):
        text = _itinerary_constraints_text(
            days=1,
            origin="",
            currency_rule_text="Quote every price in USD ($).",
            route_text="",
            budget_note="",
            stay_style="unspecified",
            traveler_count=None,
            one_way=True,
            overnight_bases="",
        )
        self.assertIn("Duration: 1 days / 0 nights", text)
        self.assertIn("Trip type: One-way (no return journey).", text)
        self.assertIn("Budget cap: none stated", text)
        self.assertNotIn("Authoritative Overnight Bases:", text)
        self.assertNotIn("Stay style:", text)


class OvernightScheduleTests(unittest.TestCase):
    def test_expands_multi_base_nights_into_per_night_schedule(self):
        hotels = [
            {"name": "Reykjavik Inn", "city": "Reykjavik", "nights": 1},
            {"name": "Vik Hotel", "city": "Vik", "nights": 2},
            {"name": "Reykjavik Inn", "city": "Reykjavik", "nights": 1},
        ]
        schedule = _overnight_schedule_text(hotels, planned_days=5)
        self.assertIn("Night 1: Reykjavik", schedule)
        self.assertIn("Night 2: Vik", schedule)
        self.assertIn("Night 3: Vik", schedule)
        self.assertIn("Night 4: Reykjavik", schedule)
        self.assertNotIn("Night 5", schedule)

    def test_schedule_notes_night_mismatch_and_empty_for_single_city(self):
        hotels = [
            {"name": "City A", "city": "A", "nights": 2},
            {"name": "City B", "city": "B", "nights": 1},
        ]
        schedule = _overnight_schedule_text(hotels, planned_days=5)
        self.assertIn("Night 3: B", schedule)
        self.assertNotIn("Night 4", schedule)
        self.assertIn("listed stays total 3 nights", schedule)
        self.assertEqual(
            _overnight_schedule_text(
                [{"name": "Hotel", "nights": None}], planned_days=4
            ),
            "",
        )
        self.assertEqual(_overnight_schedule_text(hotels, planned_days=1), "")


class DayScheduleValidationTests(unittest.TestCase):
    def test_rejects_empty_miscounted_and_nonsequential_days(self):
        self.assertIn(
            "no days",
            _day_schedule_issue([], 3),
        )
        days = [
            ItineraryDay(day_number=1, title="A"),
            ItineraryDay(day_number=2, title="B"),
        ]
        self.assertIn(
            "returned 2 days but the trip requires exactly 3 days",
            _day_schedule_issue(days, 3),
        )
        bad_numbers = [
            ItineraryDay(day_number=1, title="A"),
            ItineraryDay(day_number=3, title="B"),
            ItineraryDay(day_number=3, title="C"),
        ]
        self.assertIn("sequential", _day_schedule_issue(bad_numbers, 3))
        self.assertEqual(_day_schedule_issue(days, 2), "")


class ItineraryPromptIntegrationTests(unittest.TestCase):
    def _result(self, **overrides) -> Itinerary:
        data = {
            "duration_days": 4,
            "summary": "A four-day Lisbon plan.",
            "budget_basis": "Total for 2",
            "budget_scope": "total",
            "stay_choice": "Baixa Hotel",
            "budget_items": [
                {"category": "transport", "label": "flights", "amount": 900},
                {"category": "stays", "label": "stays", "amount": 400},
                {"category": "food", "label": "food", "amount": 300},
            ],
            "recommendations": ["Book early."],
            "followup_suggestions": ["Where to eat", "Add a day trip", "Change hotel"],
            "days": [
                ItineraryDay(day_number=index, title=f"Day {index}")
                for index in range(1, 5)
            ],
        }
        data.update(overrides)
        return Itinerary(**data)

    def _state(self) -> dict:
        return {
            "destination": "Lisbon",
            "origin": "Boston",
            "query": "Plan a 4-day one-way trip from Boston to Lisbon for 2.",
            "intent": {
                "intent_type": "new_trip",
                "duration_days": 4,
                "needs_itinerary": True,
                "currency_code": "USD",
                "traveler_count": 2,
                "stay_style": "mid_range",
                "budget_amount": 2500.0,
                "budget_scope": "total",
                "one_way": True,
                "arrival_city": "Lisbon",
                "return_city": "Lisbon",
            },
            "flight_data": {"destination": "Lisbon", "return_city": "Lisbon"},
            "flights": "Direct flight from Boston.",
            "hotels": "### Baixa Hotel\n- Nightly Rate: $150 - $250/night",
            "hotel_data": [
                {
                    "name": "Baixa Hotel",
                    "price_range": "$150 - $250/night",
                    "nights": None,
                }
            ],
            "weather": "Mild spring days.",
        }

    def test_plan_itinerary_renders_computed_constraints_and_image_rules(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=self._result())
        state = self._state()
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("System Constraints (binding, computed from the request):", prompt)
        self.assertIn("Duration: 4 days / 3 nights", prompt)
        self.assertIn("Departure origin: Boston", prompt)
        self.assertIn("Trip type: One-way (no return journey).", prompt)
        self.assertIn("Traveler budget cap: $2,500 total for the whole party", prompt)
        self.assertIn("Travelers: 2", prompt)
        self.assertIn("Stay style: mid_range", prompt)
        self.assertIn("Currency Rule: Quote every price in USD ($).", prompt)
        self.assertIn(IMAGE_INTENT_RULES, prompt)
        self.assertIn("Current Request:", prompt)
        self.assertIn("Existing Itinerary (baseline for edits and refinements):", prompt)
        self.assertIn("No prior itinerary (new trip).", prompt)
        self.assertEqual(len(result["itinerary_days"]), 4)
        self.assertEqual(result["plan"]["traveler_count"], 2)
        self.assertTrue(result["plan"]["one_way"])

    def test_plan_itinerary_uses_broad_destination_title_over_route(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=self._result(
                destination="Bangkok, Phuket, Koh Lanta, Krabi",
                destination_title="Thailand",
            )
        )
        state = self._state()
        state["destination"] = "Bangkok, Phuket, Koh Lanta, Krabi"
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["plan"]["destination_title"], "Thailand")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("broad display title in destination_title", prompt)

    def test_plan_itinerary_preserves_existing_broad_title_on_component_edit(self):
        state = self._state()
        state["intent"] = {
            "intent_type": "change_transit",
            "needs_itinerary": False,
            "duration_days": 4,
        }
        state["plan"] = {
            "destination_title": "Thailand",
            "overview_summary": "Existing plan overview.",
            "budget_items": [],
        }
        with patch("src.agents.itinerary.get_structured_llm") as structured:
            result = asyncio.run(plan_itinerary(state))

        structured.assert_not_called()
        self.assertEqual(result["plan"]["destination_title"], "Thailand")

    def test_plan_itinerary_falls_back_to_route_when_title_missing(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=self._result(
                destination="Bangkok, Phuket, Koh Lanta, Krabi",
                destination_title="",
            )
        )
        state = self._state()
        state["destination"] = "Bangkok, Phuket, Koh Lanta, Krabi"
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        self.assertEqual(
            result["plan"]["destination_title"],
            "Bangkok, Phuket, Koh Lanta, Krabi",
        )

    def test_prompt_template_stays_compact_and_shares_image_rules(self):
        self.assertLessEqual(len(ITINERARY_PROMPT), 9000)
        self.assertIn("{itinerary_constraints}", ITINERARY_PROMPT)
        self.assertIn("{image_rules}", ITINERARY_PROMPT)
        self.assertIn("{image_rules}", ADVICE_PROMPT)
        self.assertIn("image_query", IMAGE_INTENT_RULES)


if __name__ == "__main__":
    unittest.main()
