"""Tests for currency hints, router currency extraction, and budget normalization."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import ROUTER_PROMPT
from src.models.trip import Intent, Itinerary, ItineraryDay, TransitInfo
from src.utils.currency import (
    currency_rule,
    detect_currency,
    normalize_budget_currency,
    resolve_currency,
)


class RouterCurrencyExtractionTests(unittest.TestCase):
    def test_router_prompt_defines_currency_code(self):
        self.assertIn("Set currency_code to the ISO 4217 currency code", ROUTER_PROMPT)
        self.assertIn(
            "A bare '$' amount takes the traveler's origin currency", ROUTER_PROMPT
        )
        self.assertIn("the destination country's currency", ROUTER_PROMPT)

    def test_intent_coerces_currency_code(self):
        self.assertEqual(Intent(currency_code=" aud ").currency_code, "AUD")
        self.assertIsNone(Intent(currency_code="dollars").currency_code)
        self.assertIsNone(Intent().currency_code)

    def test_router_intent_carries_currency_into_state(self):
        from src.agents.router import classify_intent

        intent = Intent(
            currency_code="AUD",
            intent_type="new_trip",
            destination="Bali",
            origin="Sydney",
            duration_days=5,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=intent)
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(
                classify_intent(
                    {"query": "Plan 5 days in Bali from Sydney", "messages": []}
                )
            )
        self.assertEqual(result["intent"]["currency_code"], "AUD")


class CurrencyResolutionTests(unittest.TestCase):
    def test_router_code_wins(self):
        self.assertEqual(resolve_currency(" aud ", query="Budget $2,800"), "AUD")
        self.assertEqual(resolve_currency("GBP"), "GBP")

    def test_fallback_reads_explicit_code_or_symbol(self):
        self.assertEqual(
            resolve_currency(None, query="Trip to Japan with a budget of SGD 4,000"),
            "SGD",
        )
        self.assertEqual(resolve_currency("not-a-code", query="Budget £730"), "GBP")
        self.assertEqual(resolve_currency(None, query="Around €1,600 total"), "EUR")
        self.assertEqual(resolve_currency(None, query="Budget ₹40,000"), "INR")

    def test_ambiguous_dollar_without_router_is_undecided(self):
        self.assertIsNone(detect_currency("Trip for two with about $2,800 total"))
        self.assertIsNone(
            resolve_currency(
                "not-a-code", query="Trip for two with about $2,800 total"
            )
        )


class CurrencyRuleTests(unittest.TestCase):
    def test_dollar_codes_are_spelled_out(self):
        rule = currency_rule("AUD")
        self.assertIn("Quote every price in AUD", rule)
        self.assertIn("write 'AUD', not a bare '$'", rule)
        self.assertIn("Never mix currencies", rule)

    def test_symbol_currencies_and_generic_fallback(self):
        self.assertIn("Quote every price in USD ($).", currency_rule("USD"))
        self.assertIn("Quote every price in EUR (€).", currency_rule("EUR"))
        self.assertIn("Quote every price in THB.", currency_rule("THB"))
        self.assertIn("ONE clear currency", currency_rule(None))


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


class AgentCurrencyIntegrationTests(unittest.TestCase):
    def test_itinerary_prompt_and_budget_use_router_currency(self):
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
            "intent": {
                "duration_days": 3,
                "needs_itinerary": True,
                "currency_code": "AUD",
            },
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

    def test_flights_prompt_uses_router_currency_and_keeps_request(self):
        from src.agents.flights import find_flights

        transit = TransitInfo(origin="New York", destination="Paris", summary="Fly nonstop.")
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=transit)
        query = "Plan a 5-day trip to Paris from New York with $2,800 total"
        state = {
            "destination": "Paris",
            "origin": "New York",
            "query": query,
            "intent": {
                "needs_flights": True,
                "currency_code": "USD",
                "refinement_summary": "Couple, mid-range",
            },
            "llm_calls": 0,
        }
        with patch(
            "src.agents.flights.tavily_mcp_search",
            new=AsyncMock(return_value="search context"),
        ), patch("src.agents.flights.get_structured_llm", return_value=llm):
            asyncio.run(find_flights(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Currency Rule: Quote every price in USD ($).", prompt)
        self.assertIn(f"Traveler request: {query}", prompt)


if __name__ == "__main__":
    unittest.main()
