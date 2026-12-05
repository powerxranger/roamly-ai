"""Tests for the saved-trip history repository (Phase 1b)."""

import tempfile
import unittest
from pathlib import Path

from src.db import trips as trips_db


def _plan(**overrides):
    plan = {
        "destination_title": "Kyoto",
        "origin": "Delhi",
        "duration_label": "5 Days",
        "estimated_budget": "$1,200",
        "overview_summary": "Temples and food.",
        "followup_suggestions": [],
    }
    plan.update(overrides)
    return plan


class TripsRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await trips_db.close_trips_db()

    async def test_upsert_list_get_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))

                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-1",
                        "query": "Plan a trip to Kyoto",
                        "answer": "Here is your plan.",
                        "llm_calls": 5,
                        "plan": _plan(),
                    }
                )

                # Same thread should update, not duplicate.
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-1",
                        "query": "Make it two days longer",
                        "answer": "Updated plan.",
                        "llm_calls": 7,
                        "plan": _plan(estimated_budget="$1,500", duration_label="7 Days"),
                    }
                )

                listed = await trips_db.list_trips()
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["destination"], "Kyoto")
                self.assertEqual(listed[0]["duration_label"], "7 Days")

                trip = await trips_db.get_trip("thread-1")
                self.assertIsNotNone(trip)
                self.assertEqual(trip["plan"]["estimated_budget"], "$1,500")
                self.assertEqual(trip["query"], "Make it two days longer")
                self.assertEqual(trip["llm_calls"], 7)

                self.assertTrue(await trips_db.delete_trip("thread-1"))
                self.assertIsNone(await trips_db.get_trip("thread-1"))
                self.assertFalse(await trips_db.delete_trip("thread-1"))
            finally:
                # Windows cannot delete the temp file while aiosqlite holds it.
                await trips_db.close_trips_db()

    async def test_conversation_reply_does_not_overwrite_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-2",
                        "query": "Plan Kyoto",
                        "plan": _plan(),
                    }
                )

                # A chat follow-up can retain the previous plan in graph state,
                # but it must not overwrite the saved trip.
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-2",
                        "query": "What is the weather?",
                        "answer": "Sunny.",
                        "response_type": "conversation",
                        "plan": _plan(estimated_budget="$9,999"),
                    }
                )

                trip = await trips_db.get_trip("thread-2")
                self.assertEqual(trip["query"], "Plan Kyoto")
                self.assertEqual(trip["plan"]["estimated_budget"], "$1,200")
            finally:
                await trips_db.close_trips_db()

    async def test_calls_are_noops_without_a_store(self):
        await trips_db.close_trips_db()

        self.assertEqual(await trips_db.list_trips(), [])
        self.assertIsNone(await trips_db.get_trip("missing"))
        self.assertFalse(await trips_db.delete_trip("missing"))

        # Must not raise when history is unavailable.
        await trips_db.save_trip_from_result(
            {"thread_id": "missing", "plan": _plan()}
        )
