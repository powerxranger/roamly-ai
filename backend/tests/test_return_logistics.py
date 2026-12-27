"""Tests for return-city constraints, hotel alignment, and prompt wiring."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.flights import find_flights
from src.agents.hotels import find_hotels
from src.agents.itinerary import plan_itinerary
from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ITINERARY_PROMPT
from src.models.trip import (
    Hotel,
    HotelList,
    Itinerary,
    ItineraryDay,
    TransitInfo,
)
from src.utils.logistics import (
    align_hotels_to_return_city,
    final_overnight_city,
    first_destination_city,
    hotel_matches_city,
    return_city_constraint,
    return_logistics_ok,
)


def _stay(name: str, city: str | None, nights: int | None, location: str | None = None) -> dict:
    return {
        "name": name,
        "city": city,
        "nights": nights,
        "location": location or city,
    }


class ReturnCityConstraintTests(unittest.TestCase):
    def test_first_destination_city(self):
        self.assertEqual(first_destination_city("Lisbon & Porto, Portugal"), "Lisbon")
        self.assertEqual(
            first_destination_city("Bangkok, Phuket & Koh Lanta, Thailand"), "Bangkok"
        )
        self.assertEqual(first_destination_city("Tokyo and Kyoto, Japan"), "Tokyo")
        self.assertEqual(first_destination_city(""), "")

    def test_constraint_for_return_city_that_is_a_later_base(self):
        text = return_city_constraint("Lisbon & Porto, Portugal", "Porto")
        self.assertIn("flies home from Porto", text)
        self.assertIn("last overnight stay is in Porto", text)
        self.assertIn("never place another base after it", text)

    def test_constraint_for_round_trip_hub(self):
        text = return_city_constraint("Tokyo & Kyoto, Japan", "Tokyo")
        self.assertIn("starts and ends in Tokyo", text)
        self.assertIn("final stay in Tokyo", text)

    def test_constraint_without_return_city(self):
        self.assertIn("No separate return city", return_city_constraint("Paris", None))

    def test_prompts_carry_return_city_constraints(self):
        self.assertIn("return_airport: Airport code for the flight home", FLIGHTS_PROMPT)
        self.assertIn(
            "return_city: City the traveler departs from at the end of the trip",
            FLIGHTS_PROMPT,
        )
        self.assertIn("Return-City Constraint: {return_constraint}", HOTELS_PROMPT)
        self.assertIn(
            "make the last base satisfy the return-city constraint above",
            HOTELS_PROMPT,
        )
        self.assertIn("Return City Constraint: {return_constraint}", ITINERARY_PROMPT)
        self.assertIn("The Return City Constraint above is binding", ITINERARY_PROMPT)


class HotelAlignmentTests(unittest.TestCase):
    def test_return_city_stay_moves_to_end(self):
        hotels = [
            _stay("Home Lisbon", "Lisbon", 4),
            _stay("The Passenger", "Porto", 3),
            _stay("Aveiro Rossio", "Aveiro", 2),
        ]
        aligned, reordered = align_hotels_to_return_city(hotels, "Porto")
        self.assertTrue(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Lisbon", "Aveiro", "Porto"])
        self.assertEqual(sum(h["nights"] for h in aligned), 9)

    def test_thailand_route_ends_in_phuket(self):
        hotels = [
            _stay("NapPark", "Bangkok", 3),
            _stay("Lub d", "Phuket", 3),
            _stay("Chill & Hill", "Koh Lanta", 3),
        ]
        aligned, reordered = align_hotels_to_return_city(hotels, "Phuket")
        self.assertTrue(reordered)
        self.assertEqual(
            [h["city"] for h in aligned], ["Bangkok", "Koh Lanta", "Phuket"]
        )
        self.assertEqual(final_overnight_city(aligned), "Phuket")

    def test_location_can_match_return_city(self):
        hotels = [
            _stay("Bangkok hostel", "Bangkok", 3),
            {
                "name": "Patong stay",
                "city": None,
                "nights": 3,
                "location": "Patong Beach, Phuket",
            },
            _stay("Koh Lanta hostel", "Koh Lanta", 3),
        ]
        self.assertTrue(hotel_matches_city(hotels[1], "Phuket"))
        aligned, reordered = align_hotels_to_return_city(hotels, "Phuket")
        self.assertTrue(reordered)
        self.assertEqual(aligned[-1]["name"], "Patong stay")

    def test_round_trip_hub_order_is_not_changed(self):
        hotels = [_stay("Tokyo", "Tokyo", 3), _stay("Kyoto", "Kyoto", 3)]
        aligned, reordered = align_hotels_to_return_city(hotels, "Tokyo")
        self.assertFalse(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Tokyo", "Kyoto"])

    def test_unknown_return_city_is_unchanged(self):
        hotels = [_stay("Tokyo", "Tokyo", 3), _stay("Kyoto", "Kyoto", 3)]
        aligned, reordered = align_hotels_to_return_city(hotels, "Osaka")
        self.assertFalse(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Tokyo", "Kyoto"])
        self.assertFalse(align_hotels_to_return_city(hotels, None)[1])

    def test_single_city_alternatives_are_unchanged(self):
        hotels = [
            {"name": "Lux", "city": None, "nights": None},
            {"name": "Value", "city": None, "nights": None},
        ]
        self.assertEqual(align_hotels_to_return_city(hotels, "Paris"), (hotels, False))
        self.assertIsNone(final_overnight_city(hotels))

    def test_return_logistics_check(self):
        good = [
            _stay("Bangkok", "Bangkok", 3),
            _stay("Koh Lanta", "Koh Lanta", 3),
            _stay("Phuket", "Phuket", 3),
        ]
        bad = [
            _stay("Bangkok", "Bangkok", 3),
            _stay("Phuket", "Phuket", 3),
            _stay("Koh Lanta", "Koh Lanta", 3),
        ]
        flights = {"return_city": "Phuket"}
        self.assertTrue(return_logistics_ok(flights, good))
        self.assertFalse(return_logistics_ok(flights, bad))
        self.assertTrue(
            return_logistics_ok(
                flights,
                [_stay("Phuket", "Phuket", 1), _stay("Koh Lanta", "Koh Lanta", 1)],
            )
        )
        self.assertTrue(
            return_logistics_ok(
                flights,
                [_stay("Tokyo", "Tokyo", 3), _stay("Kyoto", "Kyoto", 3)],
            )
        )
        self.assertTrue(
            return_logistics_ok(
                flights, [{"name": "Lux", "city": None, "nights": None}]
            )
        )
        self.assertIsNone(return_logistics_ok({}, good))


class ReturnCityAgentIntegrationTests(unittest.TestCase):
    def test_flights_agent_emits_return_city_context(self):
        transit = TransitInfo(
            origin="London",
            destination="Portugal",
            departure_airport="LHR",
            arrival_airport="LIS",
            return_airport="OPO",
            return_city="Porto",
            duration="2h 40m",
            summary="Fly into Lisbon and home from Porto.",
            airlines=[],
            airports=["LHR", "LIS", "OPO"],
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=transit)
        state = {
            "destination": "Portugal",
            "origin": "London",
            "query": "Plan a 10-day trip from London to Portugal",
            "intent": {"needs_flights": True, "currency_code": "GBP"},
            "llm_calls": 0,
        }
        with patch(
            "src.agents.flights.tavily_mcp_search",
            new=AsyncMock(return_value="search context"),
        ), patch("src.agents.flights.get_structured_llm", return_value=llm):
            result = asyncio.run(find_flights(state))

        self.assertEqual(result["flight_data"]["return_city"], "Porto")
        self.assertEqual(result["flight_data"]["return_airport"], "OPO")
        self.assertIn("Return City: Porto", result["flights"])
        self.assertIn("Return Airport: OPO", result["flights"])

    def test_hotels_agent_aligns_final_stay_to_return_city(self):
        hotel_list = HotelList(
            hotels=[
                Hotel(
                    name="Home Lisbon Hostel",
                    tier="Value",
                    city="Lisbon",
                    nights=4,
                    price_range="£16 - £24/night",
                    location="Baixa, Lisbon",
                    description="Hostel in Baixa.",
                ),
                Hotel(
                    name="The Passenger Hostel",
                    tier="Value",
                    city="Porto",
                    nights=3,
                    price_range="£18 - £26/night",
                    location="São Bento, Porto",
                    description="Hostel by São Bento.",
                ),
                Hotel(
                    name="Aveiro Rossio Hostel",
                    tier="Value",
                    city="Aveiro",
                    nights=2,
                    price_range="£16 - £22/night",
                    location="Downtown, Aveiro",
                    description="Hostel in Aveiro.",
                ),
            ]
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=hotel_list)
        state = {
            "destination": "Lisbon & Porto, Portugal",
            "query": "Plan a 10-day trip from London to Portugal",
            "intent": {
                "needs_hotels": True,
                "duration_days": 10,
                "currency_code": "GBP",
                "refinement_summary": "Solo budget traveler",
            },
            "flight_data": {"return_city": "Porto", "return_airport": "OPO"},
            "llm_calls": 0,
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search",
            new=AsyncMock(return_value="context"),
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            result = asyncio.run(find_hotels(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn(
            "Return-City Constraint: The traveler flies home from Porto.", prompt
        )
        self.assertEqual(
            [h["city"] for h in result["hotel_data"]],
            ["Lisbon", "Aveiro", "Porto"],
        )
        formatted = result["hotels"]
        self.assertLess(
            formatted.index("Home Lisbon Hostel"), formatted.index("Aveiro Rossio Hostel")
        )
        self.assertLess(
            formatted.index("Aveiro Rossio Hostel"), formatted.index("The Passenger Hostel")
        )
        self.assertEqual(sum(h["nights"] for h in result["hotel_data"]), 9)

    def test_itinerary_prompt_includes_return_city_constraint(self):
        itinerary = Itinerary(
            duration_days=3,
            duration_rationale="Three days suits a short break.",
            summary="A three-day trip.",
            estimated_budget="Total for 1: €400 = flights €100 + stays €150 + food €100 + buffer €50",
            recommendations=["Book early."],
            followup_suggestions=["Add a day", "Try a tour", "Stay longer"],
            days=[
                ItineraryDay(day_number=1, title="Arrival"),
                ItineraryDay(day_number=2, title="Explore"),
                ItineraryDay(day_number=3, title="Departure"),
            ],
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=itinerary)
        state = {
            "destination": "Lisbon & Porto, Portugal",
            "origin": "London",
            "query": "Plan a 3-day trip to Lisbon and Porto from London",
            "intent": {
                "duration_days": 3,
                "needs_itinerary": True,
                "currency_code": "EUR",
            },
            "flight_data": {"return_city": "Porto", "return_airport": "OPO"},
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn(
            "Return City Constraint: The traveler flies home from Porto.", prompt
        )
        self.assertIn("last overnight stay is in Porto", prompt)


if __name__ == "__main__":
    unittest.main()
