"""Tests for quality-alignment fixes from the expanded Roamly eval suite.

Covers:
- hotel-change edits re-running the itinerary so days/summary re-anchor to the new stay
- authoritative overnight bases derived from multi-city hotel stays
- prompt guards for hotel tier fit, high-altitude pacing, and road-trip return mode
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.hotels import _hotel_quality_issues, find_hotels
from src.agents.itinerary import _overnight_bases_text, plan_itinerary
from src.agents.prompts import HOTELS_PROMPT, ROUTER_PROMPT
from src.agents.router import classify_intent
from src.models.trip import Hotel, HotelList, Intent, Itinerary, ItineraryDay
from src.utils.budget import (
    budget_total,
    clamp_budget_items_to_cap,
    format_budget,
    stay_budget_nightly_cap,
)


def _hotel_change_intent() -> Intent:
    return Intent(
        intent_type="change_hotels",
        destination="Rome",
        origin="London",
        arrival_city="Rome",
        return_city="Rome",
        duration_days=3,
        needs_flights=False,
        needs_hotels=True,
        needs_weather=False,
        needs_itinerary=False,
        refinement_summary="Switch to a boutique hotel in Trastevere",
    )


class HotelChangeReanchorsItineraryTests(unittest.TestCase):
    def _run(self, state: dict) -> dict:
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_hotel_change_intent())
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            return asyncio.run(classify_intent(state))

    def test_change_hotels_sets_needs_itinerary_when_plan_exists(self):
        state = {
            "query": "Could you switch us to a boutique hotel in Trastevere instead?",
            "destination": "Rome",
            "origin": "London",
            "itinerary_text": "### Day 1: Arrival in Rome",
            "messages": [],
        }
        result = self._run(state)
        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "change_hotels")
        self.assertTrue(intent["needs_hotels"])
        self.assertTrue(intent["needs_itinerary"])
        self.assertFalse(intent["needs_flights"])
        self.assertFalse(intent["needs_weather"])

    def test_change_hotels_forces_itinerary_even_without_existing_plan(self):
        state = {
            "query": "Switch to a boutique hotel in Trastevere",
            "destination": "Rome",
            "origin": "London",
            "messages": [],
        }
        result = self._run(state)
        self.assertTrue(result["intent"]["needs_itinerary"])


class StayStyleClassificationTests(unittest.TestCase):
    def test_intent_coerces_stay_style_to_known_tier(self):
        self.assertEqual(Intent(stay_style="luxury").stay_style, "luxury")
        self.assertEqual(Intent(stay_style="mid-range").stay_style, "mid_range")
        self.assertEqual(Intent(stay_style=None).stay_style, "unspecified")
        self.assertEqual(Intent(stay_style="not-a-tier").stay_style, "unspecified")

    def test_router_preserves_established_stay_style_on_hotel_change(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_hotel_change_intent())
        state = {
            "query": "Could you switch us to a boutique hotel in Trastevere instead?",
            "destination": "Rome",
            "origin": "London",
            "itinerary_text": "### Day 1: Arrival in Rome",
            "intent": {"stay_style": "mid_range"},
            "messages": [],
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(state))
        self.assertEqual(result["intent"]["stay_style"], "mid_range")


class OvernightBasesTests(unittest.TestCase):
    def test_multi_city_bases_are_ordered_with_total_nights(self):
        hotels = [
            {"name": "Executive Hotel Pacific", "city": "Seattle", "nights": 1},
            {"name": "Buffalo Mountain Lodge", "city": "Banff", "nights": 2},
            {"name": "Alt Banff", "city": "Banff", "nights": None},
            {"name": "Baker Creek", "city": "Lake Louise", "nights": 2},
            {"name": "Overlander", "city": "Jasper", "nights": 1},
        ]
        text = _overnight_bases_text(hotels)
        self.assertIn(
            "Seattle (1 night) -> Banff (2 nights) -> Lake Louise (2 nights) -> Jasper (1 night)",
            text,
        )
        self.assertIn("total 6 nights", text)
        self.assertIn("do not add or remove overnight bases", text)

    def test_single_city_options_have_no_authoritative_bases(self):
        hotels = [
            {"name": "Hotel A", "city": None, "nights": None},
            {"name": "Hotel B", "city": None, "nights": None},
            {"name": "Hotel C", "city": None, "nights": None},
        ]
        self.assertEqual(_overnight_bases_text(hotels), "")
        self.assertEqual(_overnight_bases_text([]), "")


class OvernightBasesPromptTests(unittest.TestCase):
    def test_itinerary_prompt_receives_authoritative_bases_from_hotels(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Itinerary(
                duration_days=7,
                duration_rationale="Seven days fits the route.",
                summary="A seven-day road trip through the Canadian Rockies.",
                estimated_budget=(
                    "Total for 2: $3,900 = rental car & fuel $600 + stays $2,100 "
                    "+ food $800 + local transport $200 + buffer $200"
                ),
                recommendations=["Book lodges early."],
                followup_suggestions=["Add a lake day", "Try a hike", "Switch stay"],
                days=[
                    ItineraryDay(day_number=index, title=f"Day {index}")
                    for index in range(1, 8)
                ],
            )
        )
        state = {
            "destination": "Banff, Jasper, and Lake Louise, Canada",
            "origin": "Seattle",
            "query": "Plan a 7-day self-drive road trip from Seattle to the Canadian Rockies",
            "intent": {
                "intent_type": "new_trip",
                "duration_days": 7,
                "needs_itinerary": True,
                "currency_code": "USD",
                "arrival_city": "Seattle",
                "return_city": "Seattle",
            },
            "flight_data": {"return_city": "Seattle"},
            "flights": "Self-drive road trip from Seattle.",
            "hotels": "### Recommended: Buffalo Mountain Lodge\n- Base: Banff (2 nights)",
            "hotel_data": [
                {"name": "Seattle Inn", "city": "Seattle", "nights": 1},
                {"name": "Buffalo Mountain Lodge", "city": "Banff", "nights": 2},
                {"name": "Baker Creek", "city": "Lake Louise", "nights": 2},
                {"name": "Overlander", "city": "Jasper", "nights": 1},
            ],
            "weather": "Mild July days.",
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Authoritative Overnight Bases:", prompt)
        self.assertIn(
            "Seattle (1 night) -> Banff (2 nights) -> Lake Louise (2 nights) -> Jasper (1 night)",
            prompt,
        )
        self.assertIn("total 6 nights", prompt)
        self.assertEqual(result["destination"], "Banff, Jasper, and Lake Louise, Canada")
        self.assertEqual(len(result["itinerary_days"]), 7)
        self.assertEqual(
            [hotel["city"] for hotel in result["plan"]["hotels"]],
            ["Seattle", "Banff", "Lake Louise", "Jasper"],
        )


class HotelQualityGuardTests(unittest.TestCase):
    def test_flags_luxury_for_non_luxury_stay_style(self):
        hotels = [
            Hotel(name="Flagship Resort", tier="Luxury"),
            Hotel(name="Midrange Inn", tier="Recommended"),
            Hotel(name="Budget Base", tier="Value"),
        ]
        issues = _hotel_quality_issues(
            hotels, stay_style="mid_range", total_nights=None
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("Flagship Resort", issues[0])
        self.assertIn("the trip is mid-range", issues[0])
        self.assertIn("Replace them with comfortable mid-range", issues[0])

        unspecified = _hotel_quality_issues(
            hotels, stay_style="unspecified", total_nights=None
        )
        self.assertEqual(len(unspecified), 1)
        self.assertIn("no luxury tier was requested", unspecified[0])

    def test_allows_luxury_when_requested_but_flags_value_option(self):
        hotels = [
            Hotel(name="Grand Palace", tier="Luxury"),
            Hotel(name="Budget Bed", tier="Value"),
            Hotel(name="Royal Suites", tier="Luxury"),
        ]
        issues = _hotel_quality_issues(
            hotels, stay_style="luxury", total_nights=None
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("Budget Bed", issues[0])
        self.assertIn("Value-tier stays do not fit this luxury request", issues[0])

    def test_flags_missing_or_wrong_multi_base_nights(self):
        hotels = [
            Hotel(name="City A Stay", tier="Recommended", city="A", nights=2),
            Hotel(name="City B Stay", tier="Boutique", city="B", nights=None),
        ]
        issues = _hotel_quality_issues(
            hotels, stay_style="mid_range", total_nights=5
        )
        self.assertEqual(len(issues), 2)
        self.assertTrue(any("needs a city and nights count" in issue for issue in issues))
        self.assertTrue(any("sum to 2, but the trip has 5 nights" in issue for issue in issues))

    def test_hotels_prompt_includes_structured_budget_cap(self):
        hotels = HotelList(
            hotels=[
                Hotel(name="Affordable Inn", tier="Recommended", price_range="$90 - $130/night")
            ]
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=hotels)
        state = {
            "destination": "Paris",
            "origin": "New York",
            "query": "Plan a 5-day trip from New York to Paris with about $2,800 total for two.",
            "intent": {
                "intent_type": "new_trip",
                "needs_hotels": True,
                "duration_days": 5,
                "currency_code": "USD",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 2800.0,
                "budget_scope": "total",
                "hotel_search_query": "Paris mid-range hotels",
            },
            "llm_calls": 0,
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search", new=AsyncMock(return_value="context")
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            asyncio.run(find_hotels(state))
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Traveler trip budget cap: $2,800 total for the party for 5 days / 4 nights", prompt)
        self.assertIn("prefer affordable options when the cap is tight", prompt)

    def test_retries_once_when_hotels_violate_policy(self):
        draft = HotelList(
            hotels=[
                Hotel(
                    name="Lake Luxury Resort",
                    tier="Luxury",
                    price_range="$500 - $800/night",
                    location="Lake",
                ),
                Hotel(
                    name="Lakeside Lodge",
                    tier="Recommended",
                    price_range="$180 - $240/night",
                    location="Lake",
                ),
                Hotel(
                    name="Valley Inn",
                    tier="Value",
                    price_range="$110 - $160/night",
                    location="Lake",
                ),
            ]
        )
        corrected = HotelList(
            hotels=[
                Hotel(
                    name="Lakeside Lodge",
                    tier="Recommended",
                    price_range="$180 - $240/night",
                    location="Lake",
                ),
                Hotel(
                    name="Valley Inn",
                    tier="Value",
                    price_range="$110 - $160/night",
                    location="Lake",
                ),
                Hotel(
                    name="Cabin Court",
                    tier="Boutique",
                    price_range="$160 - $220/night",
                    location="Lake",
                ),
            ]
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[draft, corrected])
        state = {
            "destination": "Lake District",
            "query": "Plan a 4-day mid-range hiking trip for two friends",
            "intent": {
                "intent_type": "new_trip",
                "needs_hotels": True,
                "duration_days": 4,
                "currency_code": "USD",
                "stay_style": "mid_range",
                "refinement_summary": "Mid-range hiking trip for two friends",
                "hotel_search_query": "Lake District mid-range hotels",
            },
            "llm_calls": 0,
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search", new=AsyncMock(return_value="context")
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            result = asyncio.run(find_hotels(state))

        self.assertEqual(llm.ainvoke.await_count, 2)
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Correction required before returning the final hotel list", prompt)
        self.assertIn("Lake Luxury Resort", prompt)
        self.assertNotIn("Lake Luxury Resort", [hotel["name"] for hotel in result["hotel_data"]])
        self.assertEqual([hotel["tier"] for hotel in result["hotel_data"]], ["Recommended", "Value", "Boutique"])


class BudgetReconciliationTests(unittest.TestCase):
    def test_multi_city_stays_recomputed_from_hotel_nights_and_rates(self):
        hotels = [
            {"name": "A", "nights": 2, "price_range": "$180 - $250/night"},
            {"name": "B", "nights": 1, "price_range": "$150 - $220/night"},
        ]
        items = [
            {"category": "transport", "label": "flights", "amount": 900},
            {"category": "stays", "label": "stays", "amount": 999},
            {"category": "food", "label": "food", "amount": 300},
            {"category": "buffer", "label": "buffer", "amount": 50},
        ]
        result = format_budget(
            items,
            basis="Total for 2",
            currency="USD",
            hotel_data=hotels,
            total_nights=3,
        )
        # Stays = 2 * 215 + 1 * 185 = 615; total = 900 + 615 + 300 + 50 = 1865.
        self.assertEqual(
            result,
            "Total for 2: $1,865 = flights $900 + stays $615 + food $300 + buffer $50",
        )

    def test_single_city_stays_use_first_option_midpoint_and_trip_nights(self):
        hotels = [
            {"name": "Boutique A", "nights": None, "price_range": "$145 - $190/night"},
            {"name": "Boutique B", "nights": None, "price_range": "$200 - $260/night"},
        ]
        items = [
            {"category": "transport", "label": "flights", "amount": 1000},
            {"category": "stays", "label": "stays", "amount": 500},
            {"category": "food", "label": "food", "amount": 600},
            {"category": "local_transport", "label": "local transport", "amount": 120},
            {"category": "activities", "label": "museums", "amount": 160},
            {"category": "buffer", "label": "buffer", "amount": 250},
        ]
        result = format_budget(
            items,
            basis="Total for 2",
            currency="USD",
            hotel_data=hotels,
            total_nights=4,
        )
        self.assertEqual(
            result,
            "Total for 2: $2,800 = flights $1,000 + stays $670 + food $600 "
            "+ local transport $120 + museums $160 + buffer $250",
        )

    def test_total_always_equals_sum_of_structured_items(self):
        hotels = [{"name": "Inn", "nights": None, "price_range": "$200/night"}]
        items = [
            {"category": "transport", "label": "flights", "amount": 500},
            {"category": "stays", "label": "stays", "amount": 400},
            {"category": "food", "label": "food", "amount": 200},
        ]
        result = format_budget(
            items,
            basis="Total for 2",
            currency="USD",
            hotel_data=hotels,
            total_nights=2,
        )
        # Stays = 2 * 200 = 400; components sum to 1100.
        self.assertEqual(
            result,
            "Total for 2: $1,100 = flights $500 + stays $400 + food $200",
        )

    def test_inr_amounts_keep_indian_grouping(self):
        hotels = [{"name": "Camp", "nights": 7, "price_range": "₹4,500 - ₹6,500/night"}]
        items = [
            {"category": "transport", "label": "road trip", "amount": 30000},
            {"category": "stays", "label": "stays", "amount": 45500},
            {"category": "transport", "label": "flight", "amount": 45000},
            {"category": "buffer", "label": "buffer", "amount": 1600},
        ]
        result = format_budget(
            items,
            basis="Total for 2",
            currency="INR",
            hotel_data=hotels,
            total_nights=7,
        )
        # Stays = 7 * 5,500 = 38,500; total = 30,000 + 38,500 + 45,000 + 1,600 = 1,15,100.
        self.assertEqual(
            result,
            "Total for 2: ₹1,15,100 = road trip ₹30,000 + stays ₹38,500 "
            "+ flight ₹45,000 + buffer ₹1,600",
        )

    def test_missing_stays_item_is_appended_and_empty_items_return_none(self):
        hotels = [{"name": "Inn", "nights": None, "price_range": "$100/night"}]
        self.assertIsNone(
            format_budget(
                [],
                basis="Total for 2",
                currency="USD",
                hotel_data=hotels,
                total_nights=2,
            )
        )
        result = format_budget(
            [{"category": "transport", "label": "flights", "amount": 500}],
            basis="Total for 2",
            currency="USD",
            hotel_data=hotels,
            total_nights=2,
        )
        self.assertEqual(
            result,
            "Total for 2: $700 = flights $500 + stays $200",
        )

    def test_code_currencies_use_code_marker(self):
        hotels = [{"name": "Inn", "nights": None, "price_range": "AUD 120 - 180/night"}]
        items = [
            {"category": "transport", "label": "flights", "amount": 900},
            {"category": "stays", "label": "stays", "amount": 100},
        ]
        result = format_budget(
            items,
            basis="Per person",
            currency="AUD",
            hotel_data=hotels,
            total_nights=2,
        )
        self.assertEqual(
            result,
            "Per person: AUD 1,200 = flights AUD 900 + stays AUD 300",
        )


class BudgetCapAndSelectionTests(unittest.TestCase):
    def test_selected_stay_controls_single_city_stays_total(self):
        hotels = [
            {"name": "Boutique A", "nights": None, "price_range": "$145 - $190/night"},
            {"name": "Boutique B", "nights": None, "price_range": "$200 - $260/night"},
        ]
        items = [
            {"category": "transport", "label": "flights", "amount": 1000},
            {"category": "stays", "label": "stays", "amount": 500},
            {"category": "food", "label": "food", "amount": 600},
        ]
        total = budget_total(
            items,
            hotel_data=hotels,
            total_nights=4,
            selected_stay="Boutique B",
        )
        # Boutique B midpoint 230 x 4 nights = 920; 1000 + 920 + 600 = 2520.
        self.assertEqual(total, 2520.0)
        result = format_budget(
            items,
            basis="Total for 2",
            currency="USD",
            hotel_data=hotels,
            total_nights=4,
            selected_stay="Boutique B",
        )
        self.assertEqual(
            result,
            "Total for 2: $2,520 = flights $1,000 + stays $920 + food $600",
        )

    def test_intent_coerces_budget_fields_and_preserves_on_follow_up(self):
        parsed = Intent(
            budget_amount="1,20,000",
            budget_scope="total",
            traveler_count="2",
        )
        self.assertEqual(parsed.budget_amount, 120000.0)
        self.assertEqual(parsed.budget_scope, "total")
        self.assertEqual(parsed.traveler_count, 2)

        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=_hotel_change_intent())
        state = {
            "query": "Could you switch us to a boutique hotel in Trastevere instead?",
            "destination": "Rome",
            "origin": "London",
            "itinerary_text": "Day 1",
            "intent": {
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 2800.0,
                "budget_scope": "total",
            },
            "messages": [],
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(state))
        self.assertEqual(result["intent"]["traveler_count"], 2)
        self.assertEqual(result["intent"]["budget_amount"], 2800.0)
        self.assertEqual(result["intent"]["budget_scope"], "total")

    def _itinerary(self, stay_choice: str, food: float, buffer: float) -> Itinerary:
        return Itinerary(
            duration_days=5,
            duration_rationale="Five days covers Paris well.",
            summary="A five-day Paris plan.",
            estimated_budget="Placeholder",
            budget_basis="Total for 2",
            budget_scope="total",
            stay_choice=stay_choice,
            budget_items=[
                {"category": "transport", "label": "flights", "amount": 1000},
                {"category": "stays", "label": "stays", "amount": 300},
                {"category": "food", "label": "food", "amount": food},
                {"category": "buffer", "label": "buffer", "amount": buffer},
            ],
            recommendations=["Book tickets early."],
            followup_suggestions=["Add a day", "Try cafes", "Switch stay"],
            days=[
                ItineraryDay(day_number=index, title=f"Day {index}")
                for index in range(1, 6)
            ],
        )

    def _paris_state(self) -> dict:
        return {
            "destination": "Paris",
            "origin": "New York",
            "query": "Plan a 5-day trip from New York to Paris with about $2,800 total.",
            "intent": {
                "intent_type": "new_trip",
                "duration_days": 5,
                "needs_itinerary": True,
                "currency_code": "USD",
                "traveler_count": 2,
                "budget_amount": 2800.0,
                "budget_scope": "total",
            },
            "hotel_data": [
                {"name": "Cheap Hotel", "nights": None, "price_range": "$100 - $140/night"},
                {"name": "Expensive Hotel", "nights": None, "price_range": "$250 - $350/night"},
            ],
            "hotels": "### Cheap Hotel\n- Nightly Rate: $100 - $140/night",
            "flights": "Round-trip flights from New York.",
            "weather": "Mild spring weather.",
        }

    def test_itinerary_retries_once_when_cap_is_exceeded(self):
        draft = self._itinerary("Expensive Hotel", food=600, buffer=100)
        # Reconciled draft: 1000 + (300*4 = 1200) + 600 + 100 = 2900 > 2800.
        corrected = self._itinerary("Cheap Hotel", food=500, buffer=100)
        # Reconciled corrected: 1000 + (120*4 = 480) + 500 + 100 = 2080 <= 2800.
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[draft, corrected])
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(self._paris_state()))

        self.assertEqual(llm.ainvoke.await_count, 2)
        first_prompt = llm.ainvoke.await_args_list[0].args[0][1].content
        self.assertIn("Traveler budget cap: $2,800 total for the whole party", first_prompt)
        correction_prompt = llm.ainvoke.await_args_list[1].args[0][1].content
        self.assertIn("Correction required: the reconciled structured budget totals $2,900", correction_prompt)
        self.assertIn("stay_choice", correction_prompt)
        self.assertEqual(
            result["estimated_budget"],
            "Total for 2: $2,080 = flights $1,000 + stays $480 + food $500 + buffer $100",
        )
        plan = result["plan"]
        self.assertEqual(plan["currency_code"], "USD")
        self.assertEqual(plan["duration_days"], 5)
        self.assertEqual(plan["budget_scope"], "total")
        self.assertEqual(plan["budget_basis"], "Total for 2")
        self.assertEqual(plan["stay_choice"], "Cheap Hotel")
        self.assertEqual(
            plan["budget_items"],
            [
                {"category": "transport", "label": "flights", "amount": 1000.0},
                {"category": "stays", "label": "stays", "amount": 480.0},
                {"category": "food", "label": "food", "amount": 500.0},
                {"category": "buffer", "label": "buffer", "amount": 100.0},
            ],
        )

    def test_itinerary_does_not_retry_when_within_cap(self):
        revised = self._itinerary("Cheap Hotel", food=500, buffer=100)
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=revised)
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(self._paris_state()))
        self.assertEqual(llm.ainvoke.await_count, 1)
        self.assertEqual(result["estimated_budget"].split(" = ")[0], "Total for 2: $2,080")

    def test_itinerary_rejects_over_cap_retry_and_trims_soft_items(self):
        over_cap = self._itinerary("Expensive Hotel", food=600, buffer=100)
        # Reconciled: 1000 + 1200 + 600 + 100 = 2900 > 2800 cap. Retry returns
        # the same over-cap draft; it must not be accepted via a tolerance.
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[over_cap, over_cap])
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(self._paris_state()))

        self.assertEqual(llm.ainvoke.await_count, 2)
        items = result["plan"]["budget_items"]
        self.assertEqual(sum(item["amount"] for item in items), 2800.0)
        self.assertEqual([item["category"] for item in items], ["transport", "stays", "food"])
        self.assertEqual(
            result["estimated_budget"],
            "Total for 2: $2,800 = flights $1,000 + stays $1,200 + food $600",
        )


class BudgetCapHelperTests(unittest.TestCase):
    def test_stay_share_nightly_cap_handles_scopes(self):
        self.assertEqual(stay_budget_nightly_cap(2800, "total", 2, 4), 245.0)
        self.assertEqual(stay_budget_nightly_cap(1000, "per_person", 2, 5), 140.0)
        self.assertIsNone(stay_budget_nightly_cap(0, "total", 2, 4))
        self.assertIsNone(stay_budget_nightly_cap(2800, "total", 2, None))

    def test_clamp_trims_only_soft_categories(self):
        items = [
            {"category": "transport", "label": "flights", "amount": 1000},
            {"category": "stays", "label": "stays", "amount": 1200},
            {"category": "food", "label": "food", "amount": 600},
            {"category": "buffer", "label": "buffer", "amount": 100},
        ]
        clamped, trimmed = clamp_budget_items_to_cap(items, cap=2800)
        self.assertTrue(trimmed)
        self.assertEqual(sum(item["amount"] for item in clamped), 2800.0)
        self.assertNotIn("buffer", [item["category"] for item in clamped])


class QualityPromptGuardTests(unittest.TestCase):
    def test_router_prompt_extracts_budget_cap_and_traveler_count(self):
        self.assertIn("Set traveler_count", ROUTER_PROMPT)
        self.assertIn("Set budget_amount and budget_scope", ROUTER_PROMPT)
        self.assertIn("'per_person'", ROUTER_PROMPT)
        self.assertIn("Preserve the established budget cap and scope", ROUTER_PROMPT)

    def test_router_prompt_reanchors_itinerary_for_hotel_changes(self):
        self.assertIn(
            "Set needs_hotels to True and needs_itinerary to True so the day plan and summary re-anchor",
            ROUTER_PROMPT,
        )
        self.assertIn("Set stay_style to the accommodation tier", ROUTER_PROMPT)
        self.assertIn("'budget'", ROUTER_PROMPT)
        self.assertIn("'mid_range'", ROUTER_PROMPT)
        self.assertIn("'luxury'", ROUTER_PROMPT)

    def test_hotels_prompt_matches_every_option_to_style_and_budget(self):
        self.assertIn(
            "All three must fit the traveler's stated style and budget tier",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "Never mix a value option into a luxury request",
            HOTELS_PROMPT,
        )
        self.assertIn(
            "Include every overnight stop the route needs",
            HOTELS_PROMPT,
        )

    def test_itinerary_runtime_constraints_cover_altitude_and_road_trip_policy(self):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(
            return_value=Itinerary(
                duration_days=7,
                summary="A seven-day road trip through the Canadian Rockies.",
                budget_basis="Total for 2",
                budget_scope="total",
                budget_items=[
                    {"category": "transport", "label": "rental car", "amount": 500},
                    {"category": "stays", "label": "stays", "amount": 1000},
                ],
                recommendations=["Book lodges early."],
                followup_suggestions=["Add a lake day", "Try a hike", "Switch stay"],
                days=[
                    ItineraryDay(day_number=index, title=f"Day {index}")
                    for index in range(1, 8)
                ],
            )
        )
        state = {
            "destination": "Banff and Jasper, Canada",
            "origin": "Seattle",
            "query": "Plan a 7-day self-drive road trip from Seattle to the Canadian Rockies",
            "intent": {
                "intent_type": "new_trip",
                "duration_days": 7,
                "needs_itinerary": True,
                "currency_code": "USD",
                "arrival_city": "Seattle",
                "return_city": "Seattle",
                "traveler_count": 2,
                "stay_style": "mid_range",
                "budget_amount": 3900.0,
                "budget_scope": "total",
            },
            "flight_data": {"return_city": "Seattle"},
            "flights": "Self-drive road trip from Seattle.",
            "hotels": "### Recommended: Buffalo Mountain Lodge\n- Base: Banff (2 nights)",
            "hotel_data": [
                {"name": "Seattle Inn", "city": "Seattle", "nights": 1},
                {"name": "Buffalo Mountain Lodge", "city": "Banff", "nights": 2},
                {"name": "Baker Creek", "city": "Lake Louise", "nights": 1},
                {"name": "Overlander", "city": "Jasper", "nights": 1},
                {"name": "Calgary Airport Inn", "city": "Calgary", "nights": 1},
            ],
            "weather": "Mild July days.",
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("System Constraints (binding, computed from the request):", prompt)
        self.assertIn("Duration: 7 days / 6 nights", prompt)
        self.assertIn("Trip type: Round trip", prompt)
        self.assertIn("Traveler budget cap: $3,900 total for the whole party", prompt)
        self.assertIn("Stay style: mid_range", prompt)
        self.assertIn(
            "Authoritative Overnight Bases: Seattle (1 night) -> Banff (2 nights) -> "
            "Lake Louise (1 night) -> Jasper (1 night) -> Calgary (1 night); total 6 nights",
            prompt,
        )
        self.assertEqual(len(result["itinerary_days"]), 7)


if __name__ == "__main__":
    unittest.main()
