"""Tests for the saved-trip history and transcript repository (Phase 1b)."""

import tempfile
import unittest
from pathlib import Path

import aiosqlite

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

    async def test_plan_turns_accumulate_and_update(self):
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

                # Same thread should update the trip and append a new turn pair.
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

                messages = trip["messages"]
                self.assertEqual(len(messages), 4)
                self.assertEqual(
                    [m["role"] for m in messages],
                    ["user", "assistant", "user", "assistant"],
                )
                self.assertEqual(messages[0]["content"], "Plan a trip to Kyoto")
                self.assertEqual(messages[2]["content"], "Make it two days longer")
                self.assertEqual(messages[1]["plan"]["estimated_budget"], "$1,200")
                self.assertEqual(messages[3]["plan"]["estimated_budget"], "$1,500")

                self.assertTrue(await trips_db.delete_trip("thread-1"))
                self.assertIsNone(await trips_db.get_trip("thread-1"))
                self.assertFalse(await trips_db.delete_trip("thread-1"))
            finally:
                # Windows cannot delete the temp file while aiosqlite holds it.
                await trips_db.close_trips_db()

    async def test_clarification_before_plan_is_kept(self):
        """A clarification turn must survive into the final saved transcript."""
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))

                # First turn: incomplete request -> clarification, no plan yet.
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-3",
                        "query": "Plan a trip to Boston",
                        "answer": "Where are you travelling from?",
                        "response_type": "conversation",
                        "destination": "Boston",
                        "plan": None,
                    }
                )

                # The conversation is saved as a resumable draft.
                drafts = await trips_db.list_trips()
                self.assertEqual(len(drafts), 1)
                self.assertEqual(drafts[0]["status"], "draft")
                self.assertIn("Boston", drafts[0]["title"])

                # Second turn: details supplied -> plan generated.
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-3",
                        "query": "From Delhi, 4 days, moderate budget",
                        "answer": "Here is your Boston plan.",
                        "llm_calls": 5,
                        "response_type": "plan",
                        "destination": "Boston",
                        "plan": _plan(destination_title="Boston"),
                    }
                )

                listed = await trips_db.list_trips()
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["status"], "completed")

                trip = await trips_db.get_trip("thread-3")
                self.assertEqual(len(trip["messages"]), 4)
                self.assertEqual(trip["messages"][0]["content"], "Plan a trip to Boston")
                self.assertEqual(
                    trip["messages"][1]["content"],
                    "Where are you travelling from?",
                )
                self.assertEqual(
                    trip["messages"][2]["content"],
                    "From Delhi, 4 days, moderate budget",
                )
                self.assertEqual(trip["messages"][3]["response_type"], "plan")
                self.assertEqual(trip["messages"][3]["plan"]["destination_title"], "Boston")
            finally:
                await trips_db.close_trips_db()

    async def test_chat_reply_appends_without_overwriting_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-2",
                        "query": "Plan Kyoto",
                        "answer": "Here is your plan.",
                        "plan": _plan(),
                    }
                )

                # A chat follow-up can retain the previous plan in graph state,
                # but it must not overwrite the saved plan.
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
                self.assertEqual(len(trip["messages"]), 4)
                self.assertEqual(trip["messages"][2]["content"], "What is the weather?")
                self.assertEqual(trip["messages"][3]["content"], "Sunny.")
                self.assertEqual(trip["messages"][3]["response_type"], "conversation")
                self.assertNotIn("plan", trip["messages"][3])
            finally:
                await trips_db.close_trips_db()

    async def test_conversation_only_thread_is_a_resumable_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))
                await trips_db.save_trip_from_result(
                    {
                        "thread_id": "thread-chat",
                        "query": "What are the best ramen spots in Tokyo?",
                        "answer": "Here are five spots...",
                        "response_type": "conversation",
                        "destination": "Tokyo",
                        "plan": None,
                    }
                )

                listed = await trips_db.list_trips()
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["status"], "draft")
                self.assertEqual(
                    listed[0]["title"],
                    "What are the best ramen spots in Tokyo?",
                )

                trip = await trips_db.get_trip("thread-chat")
                self.assertIsNone(trip["plan"])
                self.assertEqual(len(trip["messages"]), 2)
                self.assertEqual(trip["messages"][0]["role"], "user")
                self.assertEqual(
                    trip["messages"][1]["response_type"], "conversation"
                )
            finally:
                await trips_db.close_trips_db()

    async def test_retried_turn_is_not_duplicated(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))
                payload = {
                    "thread_id": "thread-4",
                    "query": "Plan Kyoto",
                    "answer": "Here is your plan.",
                    "plan": _plan(),
                }
                await trips_db.save_trip_from_result(payload)
                await trips_db.save_trip_from_result(payload)

                trip = await trips_db.get_trip("thread-4")
                self.assertEqual(len(trip["messages"]), 2)
            finally:
                await trips_db.close_trips_db()

    async def test_migrates_old_store_and_synthesizes_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "trips.sqlite")

            # Simulate a database created before the transcript column existed.
            async with aiosqlite.connect(db_path) as conn:
                await conn.executescript(
                    """
                    CREATE TABLE trips (
                        thread_id TEXT PRIMARY KEY,
                        user_id TEXT,
                        query TEXT,
                        title TEXT NOT NULL,
                        destination TEXT NOT NULL,
                        origin TEXT,
                        duration_label TEXT,
                        estimated_budget TEXT,
                        answer TEXT,
                        llm_calls INTEGER NOT NULL DEFAULT 0,
                        plan_json TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'completed',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    """
                )
                await conn.execute(
                    """
                    INSERT INTO trips (
                        thread_id, query, title, destination, answer,
                        llm_calls, plan_json, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "legacy",
                        "Old question",
                        "Kyoto",
                        "Kyoto",
                        "Old answer",
                        5,
                        '{"destination_title": "Kyoto"}',
                        "completed",
                        "2026-01-01T00:00:00+00:00",
                        "2026-01-01T00:00:00+00:00",
                    ),
                )
                await conn.commit()

            try:
                await trips_db.init_trips_db(db_path)
                trip = await trips_db.get_trip("legacy")

                self.assertIsNotNone(trip)
                self.assertEqual(trip["plan"]["destination_title"], "Kyoto")
                self.assertEqual(len(trip["messages"]), 2)
                self.assertEqual(trip["messages"][0]["content"], "Old question")
                self.assertEqual(trip["messages"][1]["content"], "Old answer")
                self.assertEqual(trip["messages"][1]["response_type"], "plan")
            finally:
                await trips_db.close_trips_db()
