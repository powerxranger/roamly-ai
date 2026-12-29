"""Tests for router route endpoints, stay alignment, and prompt wiring."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.flights import find_flights
from src.agents.hotels import find_hotels
from src.agents.itinerary import plan_itinerary
from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ITINERARY_PROMPT, ROUTER_PROMPT
from src.models.trip import (
    Hotel,
    HotelList,
    Intent,
    Itinerary,
    ItineraryDay,
    TransitInfo,
)
from src.utils.logistics import (
    align_hotels_to_route,
    final_overnight_city,
    first_destination_city,
    hotel_matches_city,
    return_logistics_ok,
    route_constraint,
)


def _stay(name: str, city: str | None, nights: int | None, location: str | None = None) -> dict:
    return {
        "name": name,
        "city": city,
        "nights": nights,
        "location": location or city,
    }


class RouterRouteEndpointTests(unittest.TestCase):
    def test_router_prompt_requests_route_endpoints(self):
        self.assertIn("Set arrival_city and return_city for the trip's route", ROUTER_PROMPT)
        self.assertIn("Established Arrival City: {existing_arrival}", ROUTER_PROMPT)
        self.assertIn("Established Return City: {existing_return}", ROUTER_PROMPT)
        self.assertIn("return_city: the last city of the trip, where the traveler flies home from", ROUTER_PROMPT)
        self.assertIn("never a city without an airport when a gateway is nearby", ROUTER_PROMPT)

    def test_intent_coerces_route_cities(self):
        intent = Intent(arrival_city=" Lisbon ", return_city="  Porto  ")
        self.assertEqual(intent.arrival_city, "Lisbon")
        self.assertEqual(intent.return_city, "Porto")
        self.assertIsNone(Intent(arrival_city="   ").arrival_city)
        self.assertIsNone(Intent().return_city)

    def test_router_state_carries_route_cities_and_currency(self):
        from src.agents.router import classify_intent

        intent = Intent(
            currency_code="GBP",
            intent_type="new_trip",
            destination="Portugal",
            origin="London",
            arrival_city="Lisbon",
            return_city="Porto",
            duration_days=10,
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
                    {
                        "query": "Plan a 10-day trip from London to Portugal",
                        "messages": [],
                        "intent": {"arrival_city": "Lisbon", "return_city": "Porto"},
                    }
                )
            )
        self.assertEqual(result["intent"]["arrival_city"], "Lisbon")
        self.assertEqual(result["intent"]["return_city"], "Porto")
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Established Arrival City: Lisbon", prompt)
        self.assertIn("Established Return City: Porto", prompt)


class RouteConstraintTests(unittest.TestCase):
    def test_first_destination_city(self):
        self.assertEqual(first_destination_city("Lisbon & Porto, Portugal"), "Lisbon")
        self.assertEqual(
            first_destination_city("Bangkok, Phuket & Koh Lanta, Thailand"), "Bangkok"
        )
        self.assertEqual(first_destination_city("Tokyo and Kyoto, Japan"), "Tokyo")
        self.assertEqual(first_destination_city(""), "")

    def test_constraint_pins_start_and_end_cities(self):
        text = route_constraint("Portugal", arrival_city="Lisbon", return_city="Porto")
        self.assertIn("starts in Lisbon", text)
        self.assertIn("flies home from Porto", text)
        self.assertIn("first stay is in Lisbon", text)
        self.assertIn("last overnight stay is in Porto", text)
        self.assertIn("never place another base after Porto", text)

    def test_constraint_for_round_trip_hub(self):
        text = route_constraint("Tokyo & Kyoto, Japan", arrival_city="Tokyo", return_city="Tokyo")
        self.assertIn("starts and ends in Tokyo", text)
        self.assertIn("first stay is in Tokyo", text)
        self.assertIn("last base is either in Tokyo", text)

    def test_constraint_falls_back_to_leading_destination_city(self):
        text = route_constraint("Rome, Italy")
        self.assertIn("The trip starts in Rome.", text)
        self.assertIn("flight-home city", text)
        self.assertIn("never finish at an earlier side base", text)
        self.assertIn("final destination city", route_constraint(""))

    def test_prompts_carry_route_constraints(self):
        self.assertIn("Route Endpoints: {route_context}", FLIGHTS_PROMPT)
        self.assertIn("Include the return airport too", FLIGHTS_PROMPT)
        self.assertIn("Route Constraint: {route_constraint}", HOTELS_PROMPT)
        self.assertIn("make the first and last bases satisfy the route constraint above", HOTELS_PROMPT)
        self.assertIn("Route Constraint: {route_constraint}", ITINERARY_PROMPT)
        self.assertIn("The Route Constraint above is binding", ITINERARY_PROMPT)


class HotelAlignmentTests(unittest.TestCase):
    def test_route_order_is_fixed_for_start_and_end_cities(self):
        hotels = [
            _stay("The Passenger", "Porto", 3),
            _stay("Home Lisbon", "Lisbon", 4),
            _stay("Aveiro Rossio", "Aveiro", 2),
        ]
        aligned, reordered = align_hotels_to_route(
            hotels, arrival_city="Lisbon", return_city="Porto"
        )
        self.assertTrue(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Lisbon", "Aveiro", "Porto"])
        self.assertEqual(sum(h["nights"] for h in aligned), 9)

    def test_thailand_route_ends_in_phuket(self):
        hotels = [
            _stay("NapPark", "Bangkok", 3),
            _stay("Lub d", "Phuket", 3),
            _stay("Chill & Hill", "Koh Lanta", 3),
        ]
        aligned, reordered = align_hotels_to_route(
            hotels, arrival_city="Bangkok", return_city="Phuket"
        )
        self.assertTrue(reordered)
        self.assertEqual(
            [h["city"] for h in aligned], ["Bangkok", "Koh Lanta", "Phuket"]
        )
        self.assertEqual(final_overnight_city(aligned), "Phuket")

    def test_location_can_match_route_city(self):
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
        aligned, reordered = align_hotels_to_route(
            hotels, arrival_city="Bangkok", return_city="Phuket"
        )
        self.assertTrue(reordered)
        self.assertEqual(aligned[-1]["name"], "Patong stay")

    def test_round_trip_hub_order_is_not_changed(self):
        hotels = [_stay("Tokyo", "Tokyo", 3), _stay("Kyoto", "Kyoto", 3)]
        aligned, reordered = align_hotels_to_route(
            hotels, arrival_city="Tokyo", return_city="Tokyo"
        )
        self.assertFalse(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Tokyo", "Kyoto"])

    def test_round_trip_hub_last_stay_is_preserved(self):
        hotels = [
            _stay("Vik", "Vík", 1),
            _stay("Hveragerdi", "Hveragerði", 1),
            _stay("Reykjavik", "Reykjavik", 1),
        ]
        aligned, reordered = align_hotels_to_route(
            hotels, arrival_city="Reykjavik", return_city="Reykjavik"
        )
        self.assertFalse(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Vík", "Hveragerði", "Reykjavik"])

    def test_unknown_cities_are_unchanged(self):
        hotels = [_stay("Tokyo", "Tokyo", 3), _stay("Kyoto", "Kyoto", 3)]
        aligned, reordered = align_hotels_to_route(
            hotels, arrival_city="Tokyo", return_city="Osaka"
        )
        self.assertFalse(reordered)
        self.assertEqual([h["city"] for h in aligned], ["Tokyo", "Kyoto"])
        self.assertFalse(align_hotels_to_route(hotels)[1])

    def test_single_city_alternatives_are_unchanged(self):
        hotels = [
            {"name": "Lux", "city": None, "nights": None},
            {"name": "Value", "city": None, "nights": None},
        ]
        self.assertEqual(
            align_hotels_to_route(hotels, arrival_city="Paris", return_city="Paris"),
            (hotels, False),
        )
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
        self.assertFalse(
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


class RouteEndpointAgentTests(unittest.TestCase):
    def test_flights_agent_uses_route_endpoints(self):
        transit = TransitInfo(
            origin="London",
            destination="Portugal",
            departure_airport="LHR",
            arrival_airport="LIS",
            return_city=None,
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
            "intent": {
                "needs_flights": True,
                "currency_code": "GBP",
                "arrival_city": "Lisbon",
                "return_city": "Porto",
            },
            "llm_calls": 0,
        }
        with patch(
            "src.agents.flights.tavily_mcp_search",
            new=AsyncMock(return_value="search context"),
        ), patch("src.agents.flights.get_structured_llm", return_value=llm):
            result = asyncio.run(find_flights(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn(
            "Route Endpoints: The trip starts in Lisbon and the traveler flies home from Porto.",
            prompt,
        )
        self.assertEqual(result["flight_data"]["return_city"], "Porto")
        self.assertIn("OPO", result["flight_data"]["airports"])
        self.assertIn("Return City: Porto", result["flights"])

    def test_hotels_agent_uses_route_endpoints_and_aligns_stays(self):
        hotel_list = HotelList(
            hotels=[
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
                    name="Home Lisbon Hostel",
                    tier="Value",
                    city="Lisbon",
                    nights=4,
                    price_range="£16 - £24/night",
                    location="Baixa, Lisbon",
                    description="Hostel in Baixa.",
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
            "destination": "Portugal",
            "query": "Plan a 10-day trip from London to Portugal",
            "intent": {
                "needs_hotels": True,
                "duration_days": 10,
                "currency_code": "GBP",
                "refinement_summary": "Solo budget traveler",
                "arrival_city": "Lisbon",
                "return_city": "Porto",
            },
            "llm_calls": 0,
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search",
            new=AsyncMock(return_value="context"),
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            result = asyncio.run(find_hotels(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn(
            "Route Constraint: The trip starts in Lisbon and the traveler flies home from Porto.",
            prompt,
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

    def test_itinerary_prompt_includes_route_constraint(self):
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
            "destination": "Portugal",
            "origin": "London",
            "query": "Plan a 3-day trip to Lisbon and Porto from London",
            "intent": {
                "duration_days": 3,
                "needs_itinerary": True,
                "currency_code": "EUR",
                "arrival_city": "Lisbon",
                "return_city": "Porto",
            },
            "flight_data": {"return_city": "Porto"},
        }
        with patch("src.agents.itinerary.get_structured_llm", return_value=llm):
            asyncio.run(plan_itinerary(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn(
            "Route Constraint: The trip starts in Lisbon and the traveler flies home from Porto.",
            prompt,
        )
        self.assertIn("last overnight stay is in Porto", prompt)


if __name__ == "__main__":
    unittest.main()
