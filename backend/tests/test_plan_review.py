"""Tests for the itinerary plan review + one-shot repair step."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.itinerary import plan_itinerary
from src.agents.plan_review import PlanReview, review_plan, review_plan_details
from src.models.trip import Itinerary, ItineraryDay


def _draft(*titles: str) -> Itinerary:
    day_titles = titles or ("Arrival & Harbor Walk", "Old Town & Market", "Departure")
    return Itinerary(
        destination="Riverton",
        destination_title="Riverton",
        duration_days=len(day_titles),
        summary="A short harbor trip with old-town walks.",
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
            ItineraryDay(day_number=index, title=title)
            for index, title in enumerate(day_titles, start=1)
        ],
    )


def _state(**overrides) -> dict:
    state = {
        "destination": "Riverton",
        "origin": "Dublin",
        "query": "Plan a 3-day trip to Riverton from Dublin for a couple who love museums.",
        "history": [
            "Plan a 3-day trip to Riverton from Dublin for a couple who love museums.",
            "Make Day 2 more museum-focused and keep everything else the same.",
        ],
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
        "flight_data": {
            "origin": "Dublin",
            "destination": "Riverton",
            "primary_mode": "Train",
            "fare_range": "£47 - £181 per person round trip",
            "summary": "Direct train from Dublin to Riverton.",
        },
        "flights": "Train from Dublin.",
        "weather": "Mild.",
    }
    state.update(overrides)
    return state


class PlanReviewUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_review_prompt_contains_requests_constraints_contexts_and_draft(self):
        captured: dict[str, str] = {}

        async def fake_invoke(messages):
            captured["prompt"] = messages[1].content
            return PlanReview(issues=["Add the requested art museum to Day 2."])

        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=fake_invoke)
        with patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=llm
        ):
            issues = await review_plan(
                query="Make Day 2 more museum-focused and keep everything else the same.",
                history=[
                    "Plan a 3-day trip to Riverton from Dublin for a couple who love museums.",
                ],
                constraints="- Duration: 3 days / 2 nights. Emit Day 1 through Day 3.",
                flight_data={
                    "primary_mode": "Train",
                    "fare_range": "£47 - £181 per person round trip",
                    "summary": "Direct train from Dublin to Riverton.",
                },
                hotel_data=[
                    {
                        "name": "Old Town Inn",
                        "city": None,
                        "nights": None,
                        "price_range": "£320 - £420/night",
                    }
                ],
                draft=_draft(),
                expected_days=3,
            )

        self.assertEqual(issues, ["Add the requested art museum to Day 2."])
        prompt = captured["prompt"]
        self.assertIn("Make Day 2 more museum-focused", prompt)
        self.assertIn("couple who love museums", prompt)
        self.assertIn("Duration: 3 days / 2 nights", prompt)
        self.assertIn("Train", prompt)
        self.assertIn("Old Town Inn", prompt)
        self.assertIn("Old Town & Market", prompt)
        self.assertIn("Required day count: 3.", prompt)
        self.assertIn("never to drop the request or switch to a different transport mode", prompt)
        self.assertIn("final day that ignores the Transit Context's return leg", prompt)
        self.assertIn("an N-day trip has N-1 nights", prompt)
        self.assertIn("stay type or experience", prompt)

    async def test_review_is_skipped_without_llm_key(self):
        with patch("src.agents.plan_review.has_llm_key", return_value=False), patch(
            "src.agents.plan_review.get_structured_llm"
        ) as get_llm:
            issues = await review_plan(
                query="Plan a trip",
                history=[],
                constraints="",
                flight_data={},
                hotel_data=[],
                draft=_draft(),
            )
        self.assertEqual(issues, [])
        get_llm.assert_not_called()

    async def test_review_fails_open_when_llm_raises(self):
        with patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm",
            side_effect=RuntimeError("no provider"),
        ):
            issues = await review_plan(
                query="Plan a trip",
                history=[],
                constraints="",
                flight_data={},
                hotel_data=[],
                draft=_draft(),
            )
        self.assertEqual(issues, [])

    async def test_review_deduplicates_and_caps_issues(self):
        review = PlanReview(
            issues=["", " Add museum to Day 2 ", "add museum to day 2", "b", "c", "d", "e", "f"]
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=review)
        with patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=llm
        ):
            issues = await review_plan(
                query="Plan a trip",
                history=[],
                constraints="",
                flight_data={},
                hotel_data=[],
                draft=_draft(),
            )
        self.assertEqual(issues, ["Add museum to Day 2", "b", "c", "d", "e"])

    async def test_review_details_classifies_and_caps_upstream_defects(self):
        review = PlanReview(
            issues=["Add the requested museum to Day 2."],
            hotel_replan=[" Narrow the overnight bases. ", "narrow the overnight bases.", "b", "c", "d"],
            transit_replan=["Show a realistic alternative for the long leg."],
        )
        llm = MagicMock()
        llm.ainvoke = AsyncMock(return_value=review)
        with patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=llm
        ):
            result = await review_plan_details(
                query="Plan a 6-day trip",
                history=[],
                constraints="- Duration: 6 days / 5 nights.",
                flight_data={"primary_mode": "Train", "summary": "Very long rail leg."},
                hotel_data=[{"name": "Far Lodge", "city": "Far Base", "nights": 1}],
                draft=_draft(),
                expected_days=3,
            )
        self.assertEqual(result.issues, ["Add the requested museum to Day 2."])
        self.assertEqual(result.hotel_replan, ["Narrow the overnight bases.", "b", "c"])
        self.assertEqual(result.transit_replan, ["Show a realistic alternative for the long leg."])
        prompt = llm.ainvoke.await_args.args[0][1].content
        self.assertIn("Upstream re-plan routing", prompt)
        self.assertIn("hotel_replan", prompt)
        self.assertIn("transit_replan", prompt)
        self.assertIn("near-full-loop backtrack", prompt)
        self.assertIn("an N-day trip has N-1 nights", prompt)
        self.assertIn("missing requested base", prompt)
        self.assertIn("keeps any requested mode as its primary plan", prompt)
        self.assertIn("Far Lodge", prompt)
        self.assertIn("Very long rail leg.", prompt)

    async def test_review_details_is_empty_without_llm_key(self):
        with patch("src.agents.plan_review.has_llm_key", return_value=False), patch(
            "src.agents.plan_review.get_structured_llm"
        ) as get_llm:
            result = await review_plan_details(
                query="Plan a trip",
                history=[],
                constraints="",
                flight_data={},
                hotel_data=[],
                draft=_draft(),
            )
        self.assertEqual(result, PlanReview())
        get_llm.assert_not_called()


class PlanReviewRepairIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def _patches(self, *, review_result=None, review_error=None):
        review_llm = MagicMock()
        if review_error is not None:
            review_llm.ainvoke = AsyncMock(side_effect=review_error)
        else:
            review_llm.ainvoke = AsyncMock(return_value=review_result or PlanReview())
        return review_llm

    async def test_plan_itinerary_repairs_flagged_defects(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        repaired = _draft("Arrival", "Old Town & Museum", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, repaired])
        review_llm = self._patches(
            review_result=PlanReview(issues=["Add the requested museum to Day 2."])
        )
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 2)
        self.assertEqual(result["itinerary_days"][1]["title"], "Old Town & Museum")
        repair_prompt = itinerary_llm.ainvoke.await_args_list[1].args[0][1].content
        self.assertIn("Add the requested museum to Day 2.", repair_prompt)
        self.assertIn("internal review found these material defects", repair_prompt)
        self.assertIn("Do not resolve a defect by dropping an explicitly requested", repair_prompt)
        self.assertIn("keep the request and adjust the surrounding days", repair_prompt)
        stays = next(
            item
            for item in result["plan"]["budget_items"]
            if item["category"] == "stays"
        )
        self.assertEqual(stays["amount"], 740.0)

    async def test_plan_itinerary_skips_repair_when_review_is_clean(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(return_value=draft)
        review_llm = self._patches(review_result=PlanReview(issues=[]))
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 1)
        self.assertEqual(result["itinerary_days"][1]["title"], "Old Town")

    async def test_plan_itinerary_keeps_draft_when_repair_breaks_day_count(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        broken = _draft("Arrival", "Old Town")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, broken])
        review_llm = self._patches(review_result=PlanReview(issues=["Fix Day 2."]))
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 2)
        self.assertEqual(len(result["itinerary_days"]), 3)
        self.assertEqual(result["itinerary_days"][1]["title"], "Old Town")

    async def test_plan_itinerary_keeps_draft_when_repair_raises(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, RuntimeError("repair boom")])
        review_llm = self._patches(review_result=PlanReview(issues=["Fix Day 2."]))
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 2)
        self.assertEqual(result["itinerary_days"][1]["title"], "Old Town")

    async def test_plan_itinerary_keeps_draft_when_reviewer_errors(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(return_value=draft)
        review_llm = self._patches(review_error=RuntimeError("reviewer down"))
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 1)
        self.assertEqual(result["itinerary_days"][1]["title"], "Old Town")

    async def test_plan_itinerary_replans_hotels_then_regenerates(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        regenerated = _draft("Arrival", "Compact Base", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, regenerated])
        review_llm = MagicMock()
        review_llm.ainvoke = AsyncMock(
            side_effect=[
                PlanReview(hotel_replan=["Narrow the overnight bases to a compact route."]),
                PlanReview(),
            ]
        )
        updated_hotels = [
            {"name": "Harbor House", "city": "Riverton", "nights": 1, "price_range": "GBP 120 - 160/night"},
            {"name": "Hill Lodge", "city": "Uptown", "nights": 1, "price_range": "GBP 140 - 180/night"},
        ]
        hotel_replan = AsyncMock(
            return_value={
                "hotel_data": updated_hotels,
                "hotels": "Harbor House\n\nHill Lodge",
                "llm_calls": 2,
            }
        )
        flight_replan = AsyncMock()
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ), patch("src.agents.itinerary.find_hotels", hotel_replan), patch(
            "src.agents.itinerary.find_flights", flight_replan
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 2)
        flight_replan.assert_not_awaited()
        hotel_replan.assert_awaited_once()
        self.assertEqual(
            hotel_replan.await_args.kwargs["replan_feedback"],
            ["Narrow the overnight bases to a compact route."],
        )
        regen_prompt = itinerary_llm.ainvoke.await_args_list[1].args[0][1].content
        self.assertIn("Harbor House", regen_prompt)
        self.assertIn("Riverton (1 night) -> Uptown (1 night)", regen_prompt)
        self.assertEqual(result["itinerary_days"][1]["title"], "Compact Base")
        self.assertEqual(result["hotel_data"], updated_hotels)
        self.assertEqual(result["hotels"], "Harbor House\n\nHill Lodge")
        self.assertEqual(result["llm_calls"], 4)

    async def test_plan_itinerary_replans_transit_then_regenerates(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        regenerated = _draft("Arrival", "Realistic Transit Day", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, regenerated])
        review_llm = MagicMock()
        review_llm.ainvoke = AsyncMock(
            side_effect=[
                PlanReview(transit_replan=["The round-trip rail leg is too long for the trip length."]),
                PlanReview(),
            ]
        )
        updated_transit = {
            "origin": "Dublin",
            "destination": "Riverton",
            "primary_mode": "Train",
            "mode_summary": "Direct train",
            "summary": "A realistic direct train with clear timing.",
            "return_city": "Riverton",
        }
        flight_replan = AsyncMock(
            return_value={
                "flight_data": updated_transit,
                "flights": "Recommended Transit Mode: Train\nA realistic direct train.",
                "llm_calls": 1,
            }
        )
        hotel_replan = AsyncMock()
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ), patch("src.agents.itinerary.find_hotels", hotel_replan), patch(
            "src.agents.itinerary.find_flights", flight_replan
        ):
            result = await plan_itinerary(_state())

        self.assertEqual(itinerary_llm.ainvoke.await_count, 2)
        hotel_replan.assert_not_awaited()
        flight_replan.assert_awaited_once()
        self.assertEqual(
            flight_replan.await_args.kwargs["replan_feedback"],
            ["The round-trip rail leg is too long for the trip length."],
        )
        regen_prompt = itinerary_llm.ainvoke.await_args_list[1].args[0][1].content
        self.assertIn("Recommended Transit Mode: Train", regen_prompt)
        self.assertIn("A realistic direct train.", regen_prompt)
        self.assertEqual(result["itinerary_days"][1]["title"], "Realistic Transit Day")
        self.assertEqual(result["flight_data"], updated_transit)
        self.assertEqual(result["llm_calls"], 3)

    async def test_plan_itinerary_replans_at_most_once(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        regenerated = _draft("Arrival", "Compact Base", "Departure")
        repaired = _draft("Arrival", "Compact Base & Museum", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, regenerated, repaired])
        review_llm = MagicMock()
        review_llm.ainvoke = AsyncMock(
            side_effect=[
                PlanReview(hotel_replan=["Narrow the bases."]),
                PlanReview(
                    issues=["Add the requested museum to Day 2."],
                    hotel_replan=["Still not ideal."],
                ),
            ]
        )
        hotel_replan = AsyncMock(
            return_value={
                "hotel_data": [
                    {"name": "Compact Inn", "city": "Riverton", "nights": 1},
                    {"name": "Hill Lodge", "city": "Uptown", "nights": 1},
                ],
                "hotels": "Compact Inn\n\nHill Lodge",
                "llm_calls": 1,
            }
        )
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ), patch("src.agents.itinerary.find_hotels", hotel_replan), patch(
            "src.agents.itinerary.find_flights", AsyncMock()
        ):
            result = await plan_itinerary(_state())

        hotel_replan.assert_awaited_once()
        self.assertEqual(itinerary_llm.ainvoke.await_count, 3)
        repair_prompt = itinerary_llm.ainvoke.await_args_list[2].args[0][1].content
        self.assertIn("Add the requested museum to Day 2.", repair_prompt)
        self.assertNotIn("Still not ideal.", repair_prompt)
        self.assertEqual(result["itinerary_days"][1]["title"], "Compact Base & Museum")
        self.assertEqual(result["llm_calls"], 4)

    async def test_plan_itinerary_replan_failure_falls_back_to_repair(self):
        draft = _draft("Arrival", "Old Town", "Departure")
        repaired = _draft("Arrival", "Old Town & Market", "Departure")
        itinerary_llm = MagicMock()
        itinerary_llm.ainvoke = AsyncMock(side_effect=[draft, repaired])
        review_llm = self._patches(
            review_result=PlanReview(hotel_replan=["Narrow the overnight bases."])
        )
        hotel_replan = AsyncMock(side_effect=RuntimeError("hotel planner down"))
        with patch(
            "src.agents.itinerary.get_structured_llm", return_value=itinerary_llm
        ), patch("src.agents.plan_review.has_llm_key", return_value=True), patch(
            "src.agents.plan_review.get_structured_llm", return_value=review_llm
        ), patch("src.agents.itinerary.find_hotels", hotel_replan), patch(
            "src.agents.itinerary.find_flights", AsyncMock()
        ):
            result = await plan_itinerary(_state())

        hotel_replan.assert_awaited_once()
        self.assertEqual(itinerary_llm.ainvoke.await_count, 2)
        repair_prompt = itinerary_llm.ainvoke.await_args_list[1].args[0][1].content
        self.assertIn("Narrow the overnight bases.", repair_prompt)
        self.assertEqual(result["itinerary_days"][1]["title"], "Old Town & Market")
        self.assertNotIn("hotel_data", result)


if __name__ == "__main__":
    unittest.main()
