"""Tests for self-documenting budgets and stay/base consistency checks."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.hotels import (
    _hotel_quality_issues,
    _normalize_single_city_options,
)
from src.agents.itinerary import plan_itinerary
from src.models.trip import Hotel, Itinerary, ItineraryDay
from src.utils.budget import (
    budget_notes,
    budget_total,
    stay_budget_note,
    transport_budget_note,
)
from src.utils.logistics import hotel_city_conflicts
from src.utils.plan_builder import build_trip_plan


class StayBudgetNoteTests(unittest.TestCase):
    def test_single_city_note_shows_nights_times_midpoint(self):
        hotels = [
            {"name": "Harbor House", "price_range": "£250 - £290/night"},
            {"name": "Old Town Inn", "price_range": "£320 - £420/night"},
        ]
        note = stay_budget_note(hotels, 2, "Old Town Inn", currency="GBP")
        self.assertIsNotNone(note)
        self.assertIn("2 nights x £370/night", note)
        self.assertIn("Old Town Inn", note)
        self.assertIn("= £740", note)

    def test_multi_city_note_sums_nights_times_each_midpoint(self):
        hotels = [
            {
                "name": "A",
                "city": "Riverton",
                "nights": 2,
                "price_range": "$200 - $240/night",
            },
            {
                "name": "B",
                "city": "Lakeside",
                "nights": 1,
                "price_range": "$150 - $190/night",
            },
        ]
        note = stay_budget_note(hotels, 3, None, currency="USD")
        self.assertIn("Riverton 2 nights x $220/night", note)
        self.assertIn("Lakeside 1 night x $170/night", note)
        self.assertIn("= $610", note)

    def test_note_is_omitted_when_stays_cannot_be_priced(self):
        self.assertIsNone(stay_budget_note([], 2, None, currency="USD"))
        self.assertIsNone(
            stay_budget_note(
                [
                    {
                        "name": "X",
                        "nights": None,
                        "city": "Riverton",
                        "price_range": "$100 - $200/night",
                    }
                ],
                2,
                "X",
                currency="USD",
            )
        )


class TransportBudgetNoteTests(unittest.TestCase):
    def _items(self, amount: float = 260.0, label: str = "Flights"):
        return [{"category": "transport", "label": label, "amount": amount}]

    def test_total_scope_note_multiplies_per_person_midpoint_by_travelers(self):
        note = transport_budget_note(
            self._items(),
            flight_data={"fare_range": "$80 - $180 per person round trip"},
            traveler_count=2,
            budget_scope="total",
            currency="USD",
        )
        self.assertIn("2 travelers x $130 per-person midpoint", note)
        self.assertIn("$80-$180 per person", note)
        self.assertIn("= $260", note)

    def test_note_skipped_when_amount_does_not_match_midpoint(self):
        note = transport_budget_note(
            self._items(amount=500.0),
            flight_data={"fare_range": "$80 - $180 per person round trip"},
            traveler_count=2,
            budget_scope="total",
            currency="USD",
        )
        self.assertIsNone(note)

    def test_note_skipped_without_per_person_fare(self):
        note = transport_budget_note(
            self._items(amount=130.0),
            flight_data={"fare_range": "$80 - $180 round trip"},
            traveler_count=2,
            budget_scope="total",
            currency="USD",
        )
        self.assertIsNone(note)

    def test_per_person_scope_uses_single_midpoint(self):
        note = transport_budget_note(
            self._items(amount=130.0),
            flight_data={"fare_range": "$80 - $180 per person round trip"},
            traveler_count=2,
            budget_scope="per_person",
            currency="USD",
        )
        self.assertIn("$130 per-person midpoint", note)
        self.assertNotIn("2 travelers", note)

    def test_budget_notes_combine_stays_and_flight_derivations(self):
        notes = budget_notes(
            [
                {"category": "transport", "label": "Flights", "amount": 228.0},
                {"category": "stays", "label": "Stays", "amount": 740.0},
            ],
            hotel_data=[
                {"name": "Old Town Inn", "price_range": "£320 - £420/night"}
            ],
            total_nights=2,
            selected_stay="Old Town Inn",
            flight_data={"fare_range": "£47 - £181 per person round trip"},
            traveler_count=2,
            budget_scope="total",
            currency="GBP",
        )
        self.assertEqual(len(notes), 2)
        self.assertTrue(notes[0].startswith("Stays: 2 nights x £370/night"))
        self.assertTrue(
            notes[1].startswith("Flights: 2 travelers x £114 per-person midpoint")
        )


class HotelBaseCityConsistencyTests(unittest.TestCase):
    def test_name_from_another_base_is_flagged(self):
        hotel = {
            "name": "Mitsui Garden Hotel Kyoto Shinmachi",
            "city": "Tokyo",
            "location": "Shinjuku, Tokyo",
        }
        self.assertEqual(hotel_city_conflicts(hotel, ["Tokyo", "Kyoto"]), ["Kyoto"])

    def test_location_from_another_base_is_flagged(self):
        hotel = {
            "name": "Beach Resort",
            "city": "Krabi",
            "location": "Khlong Khong, Koh Lanta",
        }
        self.assertEqual(
            hotel_city_conflicts(hotel, ["Bangkok", "Phuket", "Koh Lanta", "Krabi"]),
            ["Koh Lanta"],
        )

    def test_matching_own_city_is_not_a_conflict(self):
        hotel = {
            "name": "Fort House",
            "city": "Kochi",
            "location": "Fort Kochi, Kochi",
        }
        self.assertEqual(hotel_city_conflicts(hotel, ["Kochi", "Munnar"]), [])

    def test_unassigned_or_single_base_hotel_has_no_conflicts(self):
        self.assertEqual(
            hotel_city_conflicts(
                {"name": "Kyoto Inn", "city": "", "location": "Kyoto"},
                ["Tokyo", "Kyoto"],
            ),
            [],
        )
        self.assertEqual(
            hotel_city_conflicts(
                {"name": "Kyoto Inn", "city": "Tokyo", "location": "Tokyo"},
                ["Tokyo"],
            ),
            [],
        )

    def test_hotel_quality_issues_flag_misplaced_stay_on_multi_base_trip(self):
        hotels = [
            Hotel(
                name="Garden Hotel Kyoto Shinmachi",
                tier="Boutique",
                city="Tokyo",
                nights=3,
                price_range="$180 - $240/night",
                location="Shinjuku, Tokyo",
            ),
            Hotel(
                name="Kyoto Grand Stay",
                tier="Boutique",
                city="Kyoto",
                nights=3,
                price_range="$170 - $230/night",
                location="Central Kyoto",
            ),
        ]
        issues = _hotel_quality_issues(
            hotels,
            stay_style="mid_range",
            total_nights=6,
            multi_city=True,
            arrival_city="Tokyo",
            return_city="Kyoto",
        )
        self.assertTrue(
            any(
                "Garden Hotel Kyoto Shinmachi" in issue
                and "Tokyo" in issue
                and "Kyoto" in issue
                for issue in issues
            ),
            issues,
        )


class PlanBudgetNoteIntegrationTests(unittest.TestCase):
    def test_build_trip_plan_carries_budget_notes(self):
        plan = build_trip_plan(
            destination="Riverton",
            overview_summary="Summary",
            budget_notes=["Stays: 2 nights x $100/night = $200"],
        )
        self.assertEqual(plan["budget_notes"], ["Stays: 2 nights x $100/night = $200"])

    def test_itinerary_plan_includes_stay_and_flight_budget_notes(self):
        itinerary = Itinerary(
            duration_days=3,
            summary="A three-day harbor trip.",
            estimated_budget="Placeholder",
            budget_basis="Total for 2",
            budget_scope="total",
            stay_choice="Old Town Inn",
            budget_items=[
                {"category": "transport", "label": "Flights", "amount": 228},
                {"category": "stays", "label": "Stays", "amount": 740},
                {"category": "food", "label": "Food", "amount": 300},
            ],
            recommendations=["Book early."],
            followup_suggestions=["One", "Two", "Three"],
            days=[
                ItineraryDay(day_number=index, title=f"Day {index}")
                for index in range(1, 4)
            ],
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=itinerary)
        state = {
            "destination": "Riverton",
            "origin": "Dublin",
            "query": "Plan a 3-day trip to Riverton from Dublin.",
            "intent": {
                "intent_type": "new_trip",
                "duration_days": 3,
                "needs_itinerary": True,
                "currency_code": "GBP",
                "traveler_count": 2,
            },
            "hotel_data": [
                {"name": "Harbor House", "price_range": "£250 - £290/night"},
                {"name": "Old Town Inn", "price_range": "£320 - £420/night"},
            ],
            "hotels": "Old Town Inn",
            "flight_data": {"fare_range": "£47 - £181 per person round trip"},
            "flights": "Flights from Dublin.",
            "weather": "Mild.",
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            result = asyncio.run(plan_itinerary(state))

        notes = result["plan"]["budget_notes"]
        self.assertEqual(len(notes), 2)
        self.assertIn("2 nights x £370/night", notes[0])
        self.assertIn("2 travelers x £114 per-person midpoint", notes[1])


class NonFlightTransportNoteTests(unittest.TestCase):
    def test_road_option_note_uses_per_person_range_and_travelers(self):
        note = transport_budget_note(
            [
                {"category": "transport", "label": "Car rental, fuel, parking", "amount": 1500.0},
            ],
            flight_data={
                "road_option": {"fare_range": "$600 - $900 per person (car rental split)"}
            },
            traveler_count=2,
            budget_scope="total",
            currency="USD",
        )
        self.assertIsNotNone(note)
        self.assertIn("Road: 2 travelers x $750 per-person midpoint", note)
        self.assertIn("= $1,500", note)

    def test_train_option_note_uses_per_person_range(self):
        note = transport_budget_note(
            [
                {"category": "transport", "label": "Rail pass (2 adults)", "amount": 400.0},
            ],
            flight_data={"train_option": {"fare_range": "EUR 180 - EUR 220 per person"}},
            traveler_count=2,
            budget_scope="total",
            currency="EUR",
        )
        self.assertIsNotNone(note)
        euro = "\u20ac"
        self.assertIn(f"Rail: 2 travelers x {euro}200 per-person midpoint", note)
        self.assertIn(f"= {euro}400", note)

    def test_budget_notes_include_flight_and_road_derivations(self):
        notes = budget_notes(
            [
                {"category": "transport", "label": "Flights", "amount": 260.0},
                {"category": "transport", "label": "Car rental", "amount": 1500.0},
            ],
            flight_data={
                "fare_range": "$80 - $180 per person round trip",
                "road_option": {"fare_range": "$600 - $900 per person"},
            },
            traveler_count=2,
            budget_scope="total",
            currency="USD",
        )
        self.assertEqual(len(notes), 2)
        self.assertTrue(notes[0].startswith("Flights: 2 travelers x $130"))
        self.assertTrue(notes[1].startswith("Road: 2 travelers x $750"))

    def test_hotels_prompt_discourages_short_hop_base_splits(self):
        from src.agents.prompts import HOTELS_PROMPT

        self.assertIn("never split nights between bases under ~1 hour apart", HOTELS_PROMPT)
        self.assertIn("never repeat the same property", HOTELS_PROMPT)
        self.assertIn("keep a stay of that type as a base", HOTELS_PROMPT)
        self.assertLessEqual(len(HOTELS_PROMPT), 3000)

    def test_duplicate_hotel_properties_are_flagged(self):
        hotels = [
            Hotel(
                name="Nest Nusa Dua",
                tier="Recommended",
                city="Denpasar",
                nights=2,
                price_range="INR 5,000 - INR 7,000/night",
                location="Nusa Dua, Denpasar",
            ),
            Hotel(
                name="Samhita Ubud",
                tier="Boutique",
                city="Ubud",
                nights=2,
                price_range="INR 4,500 - INR 6,500/night",
                location="Ubud Center, Ubud",
            ),
            Hotel(
                name="Nest Nusa Dua",
                tier="Recommended",
                city="Denpasar",
                nights=2,
                price_range="INR 5,000 - INR 7,000/night",
                location="Nusa Dua, Denpasar",
            ),
        ]
        issues = _hotel_quality_issues(
            hotels,
            stay_style="mid_range",
            total_nights=6,
            multi_city=True,
            arrival_city="Denpasar",
            return_city="Denpasar",
        )
        self.assertTrue(any("duplicate hotel entries" in issue for issue in issues), issues)


class SingleCityOptionNormalizationTests(unittest.TestCase):
    def test_same_city_options_are_normalized_and_budget_prices_chosen_stay(self):
        hotels = [
            Hotel(
                name="Horti 14",
                tier="Boutique",
                city="Rome",
                nights=2,
                price_range="£180 - £240/night",
            ),
            Hotel(
                name="Santa Maria",
                tier="Boutique",
                city="Rome",
                nights=2,
                price_range="£160 - £220/night",
            ),
            Hotel(
                name="Residenza",
                tier="Boutique",
                city="Rome",
                nights=2,
                price_range="£150 - £210/night",
            ),
        ]
        normalized = _normalize_single_city_options(hotels, multi_city_expected=False)
        self.assertTrue(all(h.city is None for h in normalized))
        self.assertTrue(all(h.nights is None for h in normalized))
        amount = budget_total(
            [{"category": "stays", "label": "Stays", "amount": 1160}],
            hotel_data=[h.model_dump() for h in normalized],
            total_nights=2,
            selected_stay="Horti 14",
            budget_scope="total",
            traveler_count=2,
        )
        self.assertEqual(amount, 420.0)

    def test_multi_base_trip_options_are_untouched(self):
        hotels = [
            Hotel(name="A", tier="Recommended", city="Oslo", nights=2, price_range="£150 - £200/night"),
            Hotel(name="B", tier="Recommended", city="Bergen", nights=3, price_range="£160 - £220/night"),
        ]
        normalized = _normalize_single_city_options(hotels, multi_city_expected=True)
        self.assertEqual([h.city for h in normalized], ["Oslo", "Bergen"])
        self.assertEqual([h.nights for h in normalized], [2, 3])

    def test_loop_route_with_distinct_cities_is_untouched(self):
        hotels = [
            Hotel(name="A", tier="Recommended", city="Copenhagen", nights=2, price_range="£200 - £300/night"),
            Hotel(name="B", tier="Recommended", city="Malmö", nights=1, price_range="£90 - £130/night"),
        ]
        normalized = _normalize_single_city_options(hotels, multi_city_expected=False)
        self.assertEqual([h.city for h in normalized], ["Copenhagen", "Malmö"])
        self.assertEqual([h.nights for h in normalized], [2, 1])

    def test_single_city_options_without_city_but_nights_are_cleared(self):
        hotels = [
            Hotel(name="A", tier="Boutique", nights=4, price_range="₹2,500 - ₹4,500/night"),
            Hotel(name="B", tier="Boutique", nights=4, price_range="₹4,000 - ₹6,000/night"),
        ]
        normalized = _normalize_single_city_options(hotels, multi_city_expected=False)
        self.assertTrue(all(h.nights is None for h in normalized))

    def test_prompt_updates_for_modes_and_budget_consistency(self):
        from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ITINERARY_PROMPT

        self.assertIn("rail trip", FLIGHTS_PROMPT)
        self.assertIn("reuse the same hotel when a route returns to a base city", HOTELS_PROMPT)
        self.assertIn("rather than understating fares", ITINERARY_PROMPT)
        self.assertLessEqual(len(FLIGHTS_PROMPT), 5500)
        self.assertLessEqual(len(HOTELS_PROMPT), 3000)
        self.assertLessEqual(len(ITINERARY_PROMPT), 9000)


if __name__ == "__main__":
    unittest.main()
