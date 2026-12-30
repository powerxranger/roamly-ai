"""Behavior and integration tests for router, flights, and hotels prompts."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.flights import find_flights
from src.agents.hotels import find_hotels
from src.agents.prompts import FLIGHTS_PROMPT, HOTELS_PROMPT, ROUTER_PROMPT
from src.agents.router import classify_intent
from src.models.trip import Hotel, HotelList, Intent, TransitInfo


class PromptTemplateContractTests(unittest.TestCase):
    def test_templates_stay_compact(self):
        self.assertLessEqual(len(ROUTER_PROMPT), 8500)
        self.assertLessEqual(len(FLIGHTS_PROMPT), 5500)
        self.assertLessEqual(len(HOTELS_PROMPT), 3000)

    def test_templates_keep_required_runtime_placeholders(self):
        for placeholder in (
            "{existing_destination}",
            "{existing_origin}",
            "{existing_arrival}",
            "{existing_return}",
            "{existing_duration}",
            "{existing_dates}",
            "{existing_budget}",
            "{existing_style}",
            "{existing_travelers}",
            "{existing_currency}",
            "{conversation_context}",
            "{today}",
            "{query}",
        ):
            self.assertIn(placeholder, ROUTER_PROMPT)
        for placeholder in (
            "{origin}",
            "{destination}",
            "{transit_preferences}",
            "{currency_rule}",
            "{route_context}",
            "{flight_data}",
        ):
            self.assertIn(placeholder, FLIGHTS_PROMPT)
        for placeholder in (
            "{destination}",
            "{trip_length}",
            "{nights_rule}",
            "{stay_preferences}",
            "{currency_rule}",
            "{route_constraint}",
            "{hotel_data}",
        ):
            self.assertIn(placeholder, HOTELS_PROMPT)


class RouterPromptIntegrationTests(unittest.TestCase):
    def test_router_prompt_carries_existing_state_and_conversation(self):
        intent = Intent(
            intent_type="new_trip",
            destination="Lisbon",
            origin="New York",
            arrival_city="Lisbon",
            return_city="Lisbon",
            duration_days=5,
            travel_dates="May 2027",
            timeline_precision="month",
            currency_code="USD",
            traveler_count=2,
            stay_style="mid_range",
            budget_amount=3000.0,
            budget_scope="total",
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=intent)
        state = {
            "query": "Actually make it 5 days for two people.",
            "destination": "Lisbon",
            "origin": "New York",
            "messages": [
                MagicMock(type="human", content="Plan a trip to Lisbon in May."),
                MagicMock(type="ai", content="Where are you flying from?"),
                MagicMock(type="human", content="Actually make it 5 days for two people."),
            ],
            "intent": {
                "arrival_city": "Lisbon",
                "return_city": "Lisbon",
                "duration_days": 4,
                "budget_amount": 3000.0,
                "budget_scope": "total",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "currency_code": "USD",
                "timeline_precision": "month",
            },
            "travel_dates": "May 2027",
            "llm_calls": 0,
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = asyncio.run(classify_intent(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Destination: Lisbon", prompt)
        self.assertIn("Origin: New York", prompt)
        self.assertIn("Arrival City: Lisbon", prompt)
        self.assertIn("Return City: Lisbon", prompt)
        self.assertIn("Duration (days): 4", prompt)
        self.assertIn("Travel Dates: May 2027", prompt)
        self.assertIn("Budget: 3000.0 (total)", prompt)
        self.assertIn("Stay Style: mid_range", prompt)
        self.assertIn("Travelers: 2", prompt)
        self.assertIn("Currency: USD", prompt)
        self.assertIn("Traveler: Plan a trip to Lisbon in May.", prompt)
        self.assertIn("Query:\nActually make it 5 days for two people.", prompt)
        self.assertEqual(result["intent"]["duration_days"], 5)
        self.assertEqual(result["intent"]["traveler_count"], 2)
        self.assertEqual(result["destination"], "Lisbon")


class FlightsPromptIntegrationTests(unittest.TestCase):
    def test_flights_prompt_contains_preferences_route_currency_and_search_context(self):
        transit = TransitInfo(
            origin="London",
            destination="Lisbon",
            primary_mode="Flight",
            mode_summary="Direct flight to Lisbon",
            mode_recommendation="Flying is fastest across the distance.",
            departure_airport="LHR",
            arrival_airport="LIS",
            duration="2h 45m",
            fare_range="£120 - £240",
            summary="Fly into Lisbon and home from Porto.",
            airlines=["British Airways"],
            airports=["LHR", "LIS"],
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=transit)
        search = AsyncMock(return_value="Verified flights London to Lisbon search snippet")
        state = {
            "destination": "Lisbon",
            "origin": "London",
            "query": "Plan a 5-day trip from London to Lisbon by train if possible",
            "intent": {
                "needs_flights": True,
                "currency_code": "GBP",
                "refinement_summary": "Couple, mid-range, prefers trains",
                "arrival_city": "Lisbon",
                "return_city": "Porto",
            },
            "llm_calls": 0,
        }
        with patch("src.agents.flights.tavily_mcp_search", new=search), patch(
            "src.agents.flights.get_structured_llm", return_value=llm
        ):
            result = asyncio.run(find_flights(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Traveler Transit Preferences:", prompt)
        self.assertIn("Couple, mid-range, prefers trains", prompt)
        self.assertIn("Currency Rule: Quote every price in GBP (£).", prompt)
        self.assertIn(
            "Route Endpoints: The trip starts in Lisbon and ends in Porto, then returns home to London. Use the arrival city for the inbound gateway and the final city as the return gateway; for ground routes, include the return train/road leg to the origin.",
            prompt,
        )
        self.assertIn("Verified flights London to Lisbon search snippet", prompt)
        self.assertEqual(result["flight_data"]["source"], "live_search")
        self.assertEqual(result["flight_data"]["origin"], "London")
        self.assertEqual(result["flight_data"]["destination"], "Lisbon")


class HotelsPromptIntegrationTests(unittest.TestCase):
    def test_hotels_prompt_contains_runtime_length_budget_style_currency_and_route(self):
        hotel_list = HotelList(
            hotels=[
                Hotel(
                    name="Lisbon Stay",
                    tier="Recommended",
                    city="Lisbon",
                    nights=2,
                    price_range="£90 - £140/night",
                    location="Baixa, Lisbon",
                    description="Central stay.",
                ),
                Hotel(
                    name="Porto Stay",
                    tier="Recommended",
                    city="Porto",
                    nights=2,
                    price_range="£80 - £130/night",
                    location="Ribeira, Porto",
                    description="Riverside stay.",
                ),
            ]
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=hotel_list)
        state = {
            "destination": "Portugal",
            "query": "Plan a 5-day trip from London to Portugal for a couple on a mid-range budget",
            "intent": {
                "needs_hotels": True,
                "duration_days": 5,
                "currency_code": "GBP",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 1500.0,
                "budget_scope": "total",
                "refinement_summary": "Couple, mid-range",
                "arrival_city": "Lisbon",
                "return_city": "Porto",
                "hotel_search_query": "Portugal mid-range hotels",
            },
            "llm_calls": 0,
        }
        with patch(
            "src.agents.hotels.tavily_mcp_search",
            new=AsyncMock(return_value="Verified Lisbon and Porto hotel search snippet"),
        ), patch("src.agents.hotels.get_structured_llm", return_value=llm):
            result = asyncio.run(find_hotels(state))

        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Trip length: 5 days / 4 nights", prompt)
        self.assertIn("the trip's total of 4 nights", prompt)
        self.assertIn("Traveler trip budget cap: £1,500 total for the party for 5 days / 4 nights", prompt)
        self.assertIn("stay tier: mid_range", prompt)
        self.assertIn("Currency Rule: Quote every price in GBP (£).", prompt)
        self.assertIn(
            "Route Constraint: The trip starts in Lisbon and the traveler flies home from Porto.",
            prompt,
        )
        self.assertIn("Verified Lisbon and Porto hotel search snippet", prompt)
        self.assertEqual([h["city"] for h in result["hotel_data"]], ["Lisbon", "Porto"])


if __name__ == "__main__":
    unittest.main()
