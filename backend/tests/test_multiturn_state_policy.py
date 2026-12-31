"""Synthetic multi-turn state and routing-policy tests.

These use made-up, non-eval scenarios to pin the generic contract:

* edits and side questions never move the established destination or drop its
  duration;
* a destination switch resets the previous trip's context and research;
* a clarification reply that supplies the last missing field starts planning;
* a trip that is still missing a required field stays in clarification.
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.prompts import ROUTER_PROMPT
from src.agents.router import _resolve_route_fields, classify_intent
from src.graph.runner import _build_input
from src.models.trip import Intent


def _router_returning(intent: Intent) -> MagicMock:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=intent)
    return llm


def _pending_oslo_state(**overrides) -> dict:
    state = {
        "query": "We have 6 days.",
        "messages": [],
        "destination": "Oslo",
        "origin": "Dublin",
        "travel_dates": "late spring",
        "travel_start_date": None,
        "travel_end_date": None,
        "flights": "",
        "hotels": "",
        "weather": "",
        "itinerary_text": "",
        "llm_calls": 0,
        "intent": {
            "intent_type": "needs_details",
            "destination": "Oslo",
            "origin": "Dublin",
            "arrival_city": "Oslo",
            "return_city": "Oslo",
            "primary_city": "Oslo",
            "duration_days": None,
            "currency_code": "EUR",
            "stay_style": "mid_range",
            "traveler_count": 2,
            "budget_amount": 2400.0,
            "budget_scope": "total",
            "travel_dates": "late spring",
            "timeline_precision": "season",
            "needs_flights": False,
            "needs_hotels": False,
            "needs_weather": False,
            "needs_itinerary": False,
        },
    }
    state.update(overrides)
    return state


class RouteFieldPolicyTests(unittest.TestCase):
    def test_edit_keeps_established_destination_even_if_model_returns_side_place(self):
        destination, origin = _resolve_route_fields(
            "edit_itinerary", "Sintra", None, "Lisbon", "Dublin"
        )
        self.assertEqual(destination, "Lisbon")
        self.assertEqual(origin, "Dublin")

    def test_hotel_change_keeps_established_destination(self):
        destination, _ = _resolve_route_fields(
            "change_hotels", "Alfama", None, "Lisbon", "Dublin"
        )
        self.assertEqual(destination, "Lisbon")

    def test_same_place_rephrasing_keeps_established_spelling(self):
        destination, _ = _resolve_route_fields(
            "new_trip", "Oslo, Norway", "Dublin", "Oslo", "Dublin"
        )
        self.assertEqual(destination, "Oslo")


class FollowUpEditContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_day_trip_edit_keeps_destination_duration_and_route_cities(self):
        llm = _router_returning(
            Intent(
                intent_type="edit_itinerary",
                destination="Sintra",
                duration_days=None,
                refinement_summary="Add a day trip to Sintra on Day 3",
                needs_itinerary=True,
            )
        )
        state = {
            "query": "Add a day trip to Sintra on Day 3.",
            "messages": [],
            "destination": "Lisbon",
            "origin": "Dublin",
            "itinerary_text": "### Day 1: Arrival",
            "intent": {
                "intent_type": "new_trip",
                "destination": "Lisbon",
                "origin": "Dublin",
                "arrival_city": "Lisbon",
                "return_city": "Lisbon",
                "primary_city": "Lisbon",
                "duration_days": 4,
                "currency_code": "EUR",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 2400.0,
                "budget_scope": "total",
                "travel_dates": "May",
                "timeline_precision": "month",
            },
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "edit_itinerary")
        self.assertEqual(result["destination"], "Lisbon")
        self.assertEqual(intent["duration_days"], 4)
        self.assertEqual(intent["arrival_city"], "Lisbon")
        self.assertEqual(intent["currency_code"], "EUR")
        self.assertEqual(intent["stay_style"], "mid_range")
        self.assertEqual(intent["traveler_count"], 2)
        self.assertEqual(intent["budget_amount"], 2400.0)
        self.assertEqual(result["travel_dates"], "May")
        self.assertTrue(intent["needs_itinerary"])
        self.assertFalse(intent["needs_flights"])
        self.assertFalse(intent["needs_hotels"])
        self.assertFalse(intent["needs_weather"])

    async def test_hotel_change_mentioning_a_neighbourhood_keeps_the_city(self):
        llm = _router_returning(
            Intent(
                intent_type="change_hotels",
                destination="Alfama",
                duration_days=None,
                refinement_summary="Switch to a guesthouse in Alfama",
            )
        )
        state = {
            "query": "Switch us to a guesthouse in Alfama instead.",
            "messages": [],
            "destination": "Lisbon",
            "origin": "Dublin",
            "itinerary_text": "### Day 1: Arrival",
            "intent": {"duration_days": 4, "currency_code": "EUR"},
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(result["destination"], "Lisbon")
        self.assertEqual(intent["duration_days"], 4)
        self.assertEqual(intent["intent_type"], "change_hotels")
        self.assertTrue(intent["needs_hotels"])
        self.assertTrue(intent["needs_itinerary"])
        self.assertFalse(intent["needs_flights"])

    async def test_edit_recovers_duration_from_existing_itinerary(self):
        llm = _router_returning(
            Intent(intent_type="edit_itinerary", destination="")
        )
        state = {
            "query": "Make Day 2 quieter.",
            "messages": [],
            "destination": "Porto",
            "origin": "Dublin",
            "itinerary_text": "### Day 1: Arrival",
            "itinerary_days": [
                {"day_number": 1, "title": "Arrival"},
                {"day_number": 2, "title": "Ribeira"},
                {"day_number": 3, "title": "Departure"},
            ],
            "intent": {"intent_type": "new_trip"},
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        self.assertEqual(result["destination"], "Porto")
        self.assertEqual(result["intent"]["duration_days"], 3)
        self.assertEqual(result["intent"]["intent_type"], "edit_itinerary")

    async def test_edit_with_explicit_new_duration_respects_the_change(self):
        llm = _router_returning(
            Intent(intent_type="edit_itinerary", duration_days=5)
        )
        state = {
            "query": "Extend the trip to 5 days.",
            "messages": [],
            "destination": "Porto",
            "origin": "Dublin",
            "itinerary_text": "### Day 1: Arrival",
            "intent": {"duration_days": 3},
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        self.assertEqual(result["intent"]["duration_days"], 5)
        self.assertTrue(result["intent"]["needs_weather"])


class ClarificationCompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_duration_reply_completes_pending_trip_and_starts_planning(self):
        llm = _router_returning(
            Intent(
                intent_type="needs_details",
                destination="",
                origin=None,
                duration_days=6,
                timeline_precision="unspecified",
            )
        )
        state = _pending_oslo_state()
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "new_trip")
        self.assertEqual(intent["duration_days"], 6)
        self.assertEqual(result["destination"], "Oslo")
        self.assertEqual(result["origin"], "Dublin")
        self.assertEqual(result["travel_dates"], "late spring")
        self.assertEqual(intent["timeline_precision"], "season")
        self.assertEqual(intent["currency_code"], "EUR")
        self.assertEqual(intent["stay_style"], "mid_range")
        self.assertEqual(intent["budget_amount"], 2400.0)
        self.assertTrue(intent["needs_itinerary"])
        self.assertTrue(intent["needs_flights"])
        self.assertTrue(intent["needs_hotels"])
        self.assertTrue(intent["needs_weather"])

    async def test_origin_and_duration_reply_completes_pending_trip(self):
        llm = _router_returning(
            Intent(
                intent_type="needs_details",
                destination=None,
                origin="Dublin",
                duration_days=7,
            )
        )
        state = {
            "query": "We're flying from Dublin for 7 days. We love temples.",
            "messages": [],
            "destination": "Osaka and Kyoto",
            "origin": "",
            "travel_dates": "late spring",
            "itinerary_text": "",
            "intent": {
                "intent_type": "needs_details",
                "destination": "Osaka and Kyoto",
                "origin": None,
                "duration_days": 7,
                "timeline_precision": "season",
            },
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "new_trip")
        self.assertEqual(result["destination"], "Osaka and Kyoto")
        self.assertEqual(result["origin"], "Dublin")
        self.assertEqual(intent["duration_days"], 7)
        self.assertEqual(result["travel_dates"], "late spring")
        self.assertEqual(intent["timeline_precision"], "season")
        self.assertTrue(intent["needs_itinerary"])

    async def test_origin_only_reply_inherits_duration_and_starts_planning(self):
        llm = _router_returning(
            Intent(
                intent_type="needs_details",
                destination="",
                origin="Dublin",
                duration_days=None,
            )
        )
        state = _pending_oslo_state()
        state["origin"] = ""
        state["intent"]["origin"] = None
        state["intent"]["duration_days"] = 6
        state["query"] = "We're flying from Dublin."
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "new_trip")
        self.assertEqual(result["origin"], "Dublin")
        self.assertEqual(intent["duration_days"], 6)
        self.assertTrue(intent["needs_itinerary"])

    async def test_reply_without_destination_stays_in_clarification(self):
        llm = _router_returning(
            Intent(intent_type="needs_details", destination="", duration_days=5)
        )
        state = {
            "query": "We have 5 days.",
            "messages": [],
            "destination": "",
            "origin": "",
            "itinerary_text": "",
            "llm_calls": 0,
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertFalse(result["intent"]["needs_itinerary"])
        self.assertFalse(result["intent"]["needs_flights"])

    async def test_reply_without_origin_stays_in_clarification(self):
        llm = _router_returning(
            Intent(
                intent_type="needs_details",
                destination="Oslo",
                origin=None,
                duration_days=6,
            )
        )
        state = _pending_oslo_state(origin="")
        state["intent"]["origin"] = None
        state["intent"]["duration_days"] = None
        state["query"] = "We have 6 days."
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        self.assertFalse(result["intent"]["needs_itinerary"])
        self.assertFalse(result["intent"]["needs_flights"])


class CompletionFeasibilityConfirmationTests(unittest.IsolatedAsyncioTestCase):
    def _pending_state(self) -> dict:
        return {
            "query": "3 days.",
            "messages": [],
            "destination": "Auckland",
            "origin": "Toronto",
            "travel_dates": None,
            "itinerary_text": "",
            "llm_calls": 0,
            "intent": {
                "intent_type": "needs_details",
                "destination": "Auckland",
                "origin": "Toronto",
                "duration_days": None,
            },
        }

    async def test_completed_short_long_haul_becomes_infeasible(self):
        first = Intent(
            intent_type="needs_details",
            destination="",
            origin=None,
            duration_days=3,
        )
        confirmation = Intent(
            intent_type="infeasible",
            destination="Auckland",
            origin="Toronto",
            duration_days=3,
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[first, confirmation])
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(self._pending_state())

        intent = result["intent"]
        self.assertEqual(llm.ainvoke.await_count, 2)
        self.assertEqual(intent["intent_type"], "infeasible")
        self.assertEqual(intent["duration_days"], 3)
        self.assertEqual(result["destination"], "Auckland")
        self.assertEqual(result["origin"], "Toronto")
        for flag in (
            "needs_flights",
            "needs_hotels",
            "needs_weather",
            "needs_itinerary",
        ):
            self.assertFalse(intent[flag])

    async def test_completed_feasible_trip_promotes_to_new_trip(self):
        first = Intent(
            intent_type="needs_details",
            destination="",
            origin=None,
            duration_days=6,
        )
        confirmation = Intent(
            intent_type="new_trip",
            destination="Auckland",
            origin="Toronto",
            duration_days=6,
        )
        state = self._pending_state()
        state["query"] = "6 days."
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[first, confirmation])
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(llm.ainvoke.await_count, 2)
        self.assertEqual(intent["intent_type"], "new_trip")
        self.assertTrue(intent["needs_itinerary"])
        self.assertTrue(intent["needs_flights"])

    async def test_confirmation_failure_falls_back_to_planning(self):
        first = Intent(
            intent_type="needs_details",
            destination="",
            origin=None,
            duration_days=6,
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[first, RuntimeError("router hiccup")])
        state = self._pending_state()
        state["query"] = "6 days."
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertTrue(result["intent"]["needs_itinerary"])


class DestinationSwitchResetTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_destination_with_missing_details_drops_old_context(self):
        llm = _router_returning(
            Intent(intent_type="needs_details", destination="Krakow")
        )
        state = {
            "query": "Plan a trip to Krakow.",
            "messages": [],
            "destination": "Oslo",
            "origin": "Dublin",
            "travel_dates": "May",
            "flights": "Old Oslo flights",
            "hotels": "Old Oslo hotels",
            "weather": "Old Oslo weather",
            "itinerary_text": "### Day 1: Oslo",
            "flight_data": {"destination": "Oslo"},
            "hotel_data": [{"name": "Oslo Stay"}],
            "itinerary_days": [{"day_number": 1, "title": "Oslo"}],
            "plan": {"destination_title": "Oslo", "overview_summary": "Oslo"},
            "summary": "Oslo summary",
            "estimated_budget": "€2,400",
            "recommendations": ["Old Oslo tip"],
            "followup_suggestions": ["Old Oslo follow-up"],
            "essentials": {"country_code": "NO"},
            "llm_calls": 0,
            "intent": {
                "intent_type": "new_trip",
                "destination": "Oslo",
                "arrival_city": "Oslo",
                "return_city": "Oslo",
                "primary_city": "Oslo",
                "duration_days": 5,
                "currency_code": "EUR",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 3000.0,
                "budget_scope": "total",
                "travel_dates": "May",
                "timeline_precision": "month",
            },
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "needs_details")
        self.assertEqual(result["destination"], "Krakow")
        self.assertIsNone(intent["duration_days"])
        self.assertIsNone(intent["budget_amount"])
        self.assertEqual(intent["stay_style"], "unspecified")
        self.assertIsNone(intent["traveler_count"])
        self.assertIsNone(intent["currency_code"])
        self.assertIsNone(intent["arrival_city"])
        self.assertIsNone(result["travel_dates"])
        self.assertIsNone(result["plan"])
        self.assertIsNone(result["flight_data"])
        self.assertIsNone(result["itinerary_days"])
        self.assertIsNone(result["essentials"])
        self.assertEqual(result["itinerary_text"], "")
        self.assertEqual(result["hotels"], "")
        self.assertFalse(intent["needs_itinerary"])

    async def test_replanned_same_destination_clears_research_but_keeps_context(self):
        llm = _router_returning(
            Intent(
                intent_type="new_trip",
                destination="Oslo, Norway",
                origin="Dublin",
                duration_days=4,
                needs_flights=True,
                needs_hotels=True,
                needs_weather=True,
                needs_itinerary=True,
            )
        )
        state = {
            "query": "Plan a 4-day trip from Dublin to Oslo, Norway.",
            "messages": [],
            "destination": "Oslo",
            "origin": "Dublin",
            "travel_dates": "May",
            "flights": "Old flights",
            "hotels": "Old hotels",
            "itinerary_text": "### Day 1: Oslo",
            "flight_data": {"destination": "Oslo"},
            "itinerary_days": [{"day_number": 1, "title": "Oslo"}],
            "plan": {"destination_title": "Oslo"},
            "essentials": {"country_code": "NO"},
            "llm_calls": 0,
            "intent": {
                "intent_type": "new_trip",
                "destination": "Oslo",
                "duration_days": 5,
                "currency_code": "EUR",
                "stay_style": "mid_range",
                "traveler_count": 2,
                "budget_amount": 3000.0,
                "budget_scope": "total",
                "arrival_city": "Oslo",
                "return_city": "Oslo",
                "primary_city": "Oslo",
                "timeline_precision": "month",
            },
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            result = await classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["intent_type"], "new_trip")
        self.assertEqual(result["destination"], "Oslo")
        self.assertEqual(intent["duration_days"], 4)
        self.assertEqual(intent["currency_code"], "EUR")
        self.assertEqual(intent["stay_style"], "mid_range")
        self.assertEqual(intent["traveler_count"], 2)
        self.assertEqual(result["travel_dates"], "May")
        self.assertIsNone(result["plan"])
        self.assertIsNone(result["flight_data"])
        self.assertIsNone(result["itinerary_days"])
        self.assertIsNone(result["essentials"])
        self.assertEqual(result["flights"], "")
        self.assertEqual(result["hotels"], "")
        self.assertEqual(result["itinerary_text"], "")
        self.assertTrue(intent["needs_itinerary"])
        self.assertTrue(intent["needs_flights"])
        self.assertTrue(intent["needs_hotels"])
        self.assertTrue(intent["needs_weather"])


class PromptAndRunnerContractTests(unittest.TestCase):
    def test_router_prompt_shows_existing_one_way_state(self):
        self.assertIn("{existing_one_way}", ROUTER_PROMPT)
        self.assertIn("One-way trip:", ROUTER_PROMPT)
        self.assertLessEqual(len(ROUTER_PROMPT), 8500)

    def test_router_prompt_treats_explicit_start_city_as_origin(self):
        self.assertIn("When the route explicitly starts in a named city", ROUTER_PROMPT)
        self.assertIn(
            "do not ask for a departure city when the starting city is given",
            ROUTER_PROMPT,
        )
        self.assertLessEqual(len(ROUTER_PROMPT), 8500)

    def test_router_prompt_states_explicit_count_precedence(self):
        self.assertIn("explicit number of days or nights", ROUTER_PROMPT)
        self.assertIn("even when an idiom such as 'weekend' or 'long weekend' is also present", ROUTER_PROMPT)
        # Keep concrete eval-task phrasing out of the prompt.
        self.assertNotIn("3-day long weekend", ROUTER_PROMPT)

    def test_prompt_includes_existing_one_way_flag(self):
        llm = _router_returning(
            Intent(intent_type="question", destination="Oslo")
        )
        state = {
            "query": "Is Oslo expensive?",
            "messages": [],
            "destination": "Oslo",
            "origin": "Dublin",
            "itinerary_text": "### Day 1",
            "llm_calls": 0,
            "intent": {"one_way": True, "duration_days": 4},
        }
        with patch("src.agents.router.get_structured_llm", return_value=llm):
            asyncio.run(classify_intent(state))
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("One-way trip: Yes", prompt)

    def test_build_input_carries_intent_into_follow_up_turn(self):
        prior_intent = {
            "intent_type": "new_trip",
            "duration_days": 4,
            "origin": "Dublin",
            "currency_code": "EUR",
        }
        existing = {
            "user_id": "traveler-1",
            "query": "Plan a trip to Oslo",
            "destination": "Oslo",
            "origin": "Dublin",
            "intent": prior_intent,
            "history": ["Plan a trip to Oslo"],
        }
        built = _build_input("We have 4 days.", existing, "traveler-1")
        self.assertEqual(built["intent"], prior_intent)
        self.assertEqual(built["destination"], "Oslo")
        self.assertEqual(built["origin"], "Dublin")
        self.assertEqual(
            built["history"], ["Plan a trip to Oslo", "We have 4 days."]
        )


if __name__ == "__main__":
    unittest.main()
