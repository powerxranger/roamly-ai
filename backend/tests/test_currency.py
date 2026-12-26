"""Tests for currency hints and budget normalization."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.models.trip import Itinerary, ItineraryDay
from src.utils.currency import (
    currency_rule,
    normalize_budget_currency,
    preferred_currency,
)


class PreferredCurrencyTests(unittest.TestCase):
    def test_explicit_code_in_request_wins(self):
        self.assertEqual(
            preferred_currency(
                query="Trip to Japan with a budget of SGD 4,000",
                origin="Sydney",
            ),
            "SGD",
        )

    def test_dollar_amount_uses_origin_currency(self):
        self.assertEqual(
            preferred_currency(
                query="Trip for two with about $2,800 total",
                origin="Sydney",
                destination="Bali",
            ),
            "AUD",
        )
        self.assertEqual(
            preferred_currency(
                query="Trip for two with about $2,800 total",
                origin="New York",
                destination="Paris",
            ),
            "USD",
        )

    def test_pound_euro_and_rupee_symbols(self):
        self.assertEqual(preferred_currency(query="Budget £730", origin="London"), "GBP")
        self.assertEqual(
            preferred_currency(query="Around €1,600 total", origin="London"), "EUR"
        )
        self.assertEqual(preferred_currency(query="Budget ₹40,000", origin="Delhi"), "INR")

    def test_origin_maps_when_no_amount_is_given(self):
        self.assertEqual(
            preferred_currency(query="Plan a trip", origin="Sydney", destination="Thailand"),
            "AUD",
        )
        self.assertEqual(
            preferred_currency(query="Plan a trip", origin="Singapore", destination="Japan"),
            "SGD",
        )

    def test_destination_fallback(self):
        self.assertEqual(
            preferred_currency(query="Plan a trip", destination="Rome, Italy"), "EUR"
        )
        self.assertIsNone(preferred_currency(query="Plan a trip"))

    def test_currency_rule_names_code_and_warns_about_bare_dollar(self):
        rule = currency_rule("AUD")
        self.assertIn("Quote every price in AUD", rule)
        self.assertIn("not a bare '$'", rule)
        self.assertIn("Never mix currencies", rule)
        self.assertIn("ONE clear currency", currency_rule(None))
        self.assertIn("Quote every price in EUR (€).", currency_rule("EUR"))


class NormalizeBudgetCurrencyTests(unittest.TestCase):
    def test_aud_total_upgrades_dollar_components(self):
        budget = (
            "Per person: AUD 1,300 = flights $700 + stays $270 + food $200 "
            "+ local transport $80 + buffer $50"
        )
        self.assertEqual(
            normalize_budget_currency(budget, currency_hint="AUD"),
            "Per person: AUD 1,300 = flights AUD 700 + stays AUD 270 + food AUD 200 "
            "+ local transport AUD 80 + buffer AUD 50",
        )

    def test_aud_prefix_dollar_is_normalized(self):
        budget = "Total for 2: A$12,600 = flights AU$2,650 + stays $6,300 + spa $1,000"
        self.assertEqual(
            normalize_budget_currency(budget, currency_hint="AUD"),
            "Total for 2: AUD 12,600 = flights AUD 2,650 + stays AUD 6,300 + spa AUD 1,000",
        )

    def test_bare_dollar_total_with_aud_hint_becomes_aud(self):
        budget = "Per person: $1,300 = flights $700 + stays $600"
        self.assertEqual(
            normalize_budget_currency(budget, currency_hint="AUD"),
            "Per person: AUD 1,300 = flights AUD 700 + stays AUD 600",
        )

    def test_symbol_total_rewrites_mismatched_symbols(self):
        budget = "Total for 2: €1,650 = flights £300 + stays $600 + buffer €150"
        self.assertEqual(
            normalize_budget_currency(budget, currency_hint="EUR"),
            "Total for 2: €1,650 = flights €300 + stays €600 + buffer €150",
        )

    def test_already_consistent_budget_is_unchanged(self):
        budget = (
            "Total for 2: $2,800 = flights $1,150 + stays $900 + food $500 "
            "+ buffer $100"
        )
        self.assertEqual(normalize_budget_currency(budget, currency_hint="USD"), budget)

    def test_plain_text_without_equals_is_unchanged(self):
        self.assertEqual(normalize_budget_currency("Budget varies", "AUD"), "Budget varies")
        self.assertIsNone(normalize_budget_currency(None, "AUD"))


class ItineraryCurrencyIntegrationTests(unittest.TestCase):
    def test_itinerary_prompt_and_budget_use_one_currency(self):
        from src.agents.itinerary import plan_itinerary

        itinerary = Itinerary(
            duration_days=3,
            duration_rationale="Three days suits a short break.",
            summary="A three-day trip from Sydney to Bali.",
            estimated_budget="Per person: AUD 1,300 = flights $700 + stays $600",
            recommendations=["Book early."],
            followup_suggestions=["Add a spa day", "Try a cooking class", "Visit Uluwatu"],
            days=[
                ItineraryDay(
                    day_number=1,
                    title="Arrival",
                    morning="Fly from Sydney.",
                    afternoon="Check in.",
                    evening="Beach walk.",
                    highlights=["Arrival"],
                ),
                ItineraryDay(day_number=2, title="Beach day"),
                ItineraryDay(day_number=3, title="Departure"),
            ],
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=itinerary)

        state = {
            "destination": "Bali",
            "origin": "Sydney",
            "query": "Plan a 3-day budget trip to Bali from Sydney",
            "intent": {"duration_days": 3, "needs_itinerary": True},
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Currency Rule: Quote every price in AUD", prompt)
        self.assertEqual(
            result["estimated_budget"],
            "Per person: AUD 1,300 = flights AUD 700 + stays AUD 600",
        )
        self.assertIn(
            "Total Estimated Budget: Per person: AUD 1,300 = flights AUD 700",
            result["messages"][0].content,
        )


if __name__ == "__main__":
    unittest.main()
