"""Routing fields and plan titles must never carry a raw question."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from src.agents.itinerary import _resolve_plan_destination, plan_itinerary
from src.agents.router import (
    _conversation_messages,
    _format_conversation,
    _resolve_route_fields,
    classify_intent,
)
from src.models.trip import Intent, Itinerary, ItineraryDay


class RouteFieldResolutionTests(unittest.TestCase):
    def test_question_turn_does_not_store_the_raw_query(self):
        destination, origin = _resolve_route_fields(
            "question",
            "",
            None,
            "",
            "",
        )

        self.assertEqual(destination, "")
        self.assertEqual(origin, "")

    def test_question_turn_may_name_a_concrete_place(self):
        destination, _ = _resolve_route_fields(
            "question",
            "Mumbai",
            None,
            "",
            "",
        )

        self.assertEqual(destination, "Mumbai")

    def test_sentence_shaped_router_destination_is_rejected(self):
        destination, origin = _resolve_route_fields(
            "new_trip",
            "Where is the best Vada Pav?",
            "Delhi",
            "",
            "",
        )

        self.assertEqual(destination, "")
        self.assertEqual(origin, "Delhi")

    def test_follow_up_uses_the_extracted_destination(self):
        destination, origin = _resolve_route_fields(
            "new_trip",
            "Mumbai",
            "Delhi",
            "",
            "",
        )

        self.assertEqual(destination, "Mumbai")
        self.assertEqual(origin, "Delhi")

    def test_established_destination_survives_when_the_router_omits_it(self):
        destination, origin = _resolve_route_fields(
            "edit_itinerary",
            "",
            "",
            "Mumbai",
            "Delhi",
        )

        self.assertEqual(destination, "Mumbai")
        self.assertEqual(origin, "Delhi")

    def test_off_topic_keeps_the_established_trip(self):
        destination, origin = _resolve_route_fields(
            "off_topic",
            "A random place",
            "Another place",
            "Mumbai",
            "Delhi",
        )

        self.assertEqual(destination, "Mumbai")
        self.assertEqual(origin, "Delhi")


class ConversationContextTests(unittest.TestCase):
    def test_prior_turns_are_included_and_the_current_query_is_not(self):
        messages = [
            HumanMessage(content="Hi"),
            AIMessage(content="Where would you like to go?"),
            HumanMessage(content="Take me there from Delhi"),
        ]

        context = _format_conversation(messages[:-1])

        self.assertIn("Traveler: Hi", context)
        self.assertIn("Roamly: Where would you like to go?", context)
        self.assertNotIn("Take me there", context)

    def test_long_answers_are_truncated(self):
        messages = [AIMessage(content="Mumbai " + "x" * 800)]

        context = _format_conversation(messages, max_chars=100)

        self.assertLess(len(context), 200)
        self.assertTrue(context.endswith("…"))

    def test_empty_history_has_an_explicit_fallback(self):
        self.assertEqual(_format_conversation([]), "No prior conversation.")

    def test_internal_progress_notes_are_skipped(self):
        messages = [
            HumanMessage(content="Plan a trip to Mumbai"),
            AIMessage(content="Flight recommendations generated"),
            AIMessage(content="Hotel recommendations generated"),
            AIMessage(content="Weather recommendations generated"),
            AIMessage(content="Here is your Mumbai itinerary."),
        ]

        context = _format_conversation(messages)

        self.assertIn("Traveler: Plan a trip to Mumbai", context)
        self.assertIn("Roamly: Here is your Mumbai itinerary.", context)
        self.assertNotIn("recommendations generated", context)

    def test_older_user_turns_are_dropped(self):
        messages = [HumanMessage(content=f"turn {index}") for index in range(5)]

        context = _format_conversation(messages, max_human_messages=2)

        self.assertNotIn("turn 2", context)
        self.assertIn("turn 3", context)
        self.assertIn("turn 4", context)

    def test_selected_turns_keep_chronological_order(self):
        messages = [
            HumanMessage(content="first question"),
            AIMessage(content="first answer"),
            HumanMessage(content="second question"),
            AIMessage(content="second answer"),
        ]

        context = _format_conversation(messages)

        self.assertLess(
            context.index("first question"),
            context.index("second question"),
        )
        self.assertLess(
            context.index("second question"),
            context.index("second answer"),
        )
        self.assertNotIn("first answer", context)

    def test_current_query_is_dropped_when_trailing(self):
        messages = [
            HumanMessage(content="Where is the best Vada Pav?"),
            HumanMessage(content="Take me there from Delhi"),
        ]

        self.assertEqual(
            _conversation_messages(messages, "Take me there from Delhi"),
            messages[:1],
        )

    def test_prior_turns_are_kept_when_the_query_is_not_trailing(self):
        messages = [
            HumanMessage(content="Hi"),
            AIMessage(content="Where would you like to go?"),
        ]

        self.assertEqual(
            _conversation_messages(messages, "Take me there from Delhi"),
            messages,
        )

    def test_router_prompt_contains_prior_turns_and_not_the_current_query(self):
        captured = {}

        class CaptureChain:
            async def ainvoke(self, messages):
                captured["prompt"] = messages[-1].content
                return Intent(
                    intent_type="question",
                    destination="",
                    needs_itinerary=False,
                )

        state = {
            "query": "Take me there from Delhi",
            "messages": [
                HumanMessage(content="Where is the best Vada Pav?"),
                AIMessage(content="Mumbai is famous for vada pav."),
                HumanMessage(content="Take me there from Delhi"),
            ],
        }

        with patch("src.agents.router.get_structured_llm", return_value=CaptureChain()):
            asyncio.run(classify_intent(state))

        prompt = captured["prompt"]
        self.assertIn("Traveler: Where is the best Vada Pav?", prompt)
        self.assertIn("Roamly: Mumbai is famous for vada pav.", prompt)
        self.assertNotIn("Traveler: Take me there from Delhi", prompt)


class PlanDestinationTests(unittest.TestCase):
    def test_itinerary_answer_wins_over_dirty_routing_state(self):
        self.assertEqual(
            _resolve_plan_destination(
                "Mumbai",
                "Where is the best Vada Pav",
                "Mumbai",
            ),
            "Mumbai",
        )

    def test_routing_destination_is_used_when_the_itinerary_omits_it(self):
        self.assertEqual(
            _resolve_plan_destination("", "Mumbai", "Mumbai"),
            "Mumbai",
        )

    def test_transit_destination_is_the_fallback(self):
        self.assertEqual(
            _resolve_plan_destination("", "", "Mumbai"),
            "Mumbai",
        )

    def test_whitespace_is_normalized(self):
        self.assertEqual(
            _resolve_plan_destination("  Tokyo   & Kyoto  ", "", ""),
            "Tokyo & Kyoto",
        )

    def test_question_mark_candidate_is_skipped(self):
        self.assertEqual(
            _resolve_plan_destination("Where is it?", "", "Mumbai"),
            "Mumbai",
        )

    def test_overlong_candidate_is_skipped(self):
        self.assertEqual(
            _resolve_plan_destination("x" * 100, "", "Mumbai"),
            "Mumbai",
        )

    def test_multiline_candidate_is_skipped(self):
        self.assertEqual(
            _resolve_plan_destination("Mumbai\nDelhi", "", "Mumbai"),
            "Mumbai",
        )

    def test_all_empty_stays_empty(self):
        self.assertEqual(_resolve_plan_destination("", None, "   "), "")


class PlannerDestinationTests(unittest.TestCase):
    def test_planner_prefers_the_itinerary_destination_over_dirty_state(self):
        generated = Itinerary(
            destination="Mumbai",
            summary="A three-day vada pav trip from Delhi to Mumbai.",
            days=[
                ItineraryDay(day_number=day, title=f"Day {day}")
                for day in (1, 2, 3)
            ],
        )
        chain = MagicMock()
        chain.ainvoke = AsyncMock(return_value=generated)
        state = {
            "destination": "Where is the best Vada Pav",
            "origin": "Delhi",
            "query": "Take me there from Delhi",
            "intent": {"needs_itinerary": True, "duration_days": 3},
            "flight_data": {"destination": "Mumbai"},
            "llm_calls": 0,
        }

        with patch("src.agents.itinerary.get_structured_llm", return_value=chain):
            result = asyncio.run(plan_itinerary(state))

        self.assertEqual(result["destination"], "Mumbai")
        self.assertEqual(result["plan"]["destination_title"], "Mumbai")
