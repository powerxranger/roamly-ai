"""Tests for trip history, transcripts, and guest-profile scoping."""

import hashlib
import tempfile
import unittest
from pathlib import Path

import aiosqlite

from src.db import trips as trips_db
from src.graph.runner import _build_input

USER = "user-1"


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


async def _save(result, user_id=USER):
    await trips_db.save_trip_from_result(result, user_id)


class TripsRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await trips_db.close_trips_db()

    async def test_reports_the_active_trip_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))
                self.assertEqual(trips_db.get_trips_backend(), "sqlite")
            finally:
                await trips_db.close_trips_db()

        self.assertEqual(trips_db.get_trips_backend(), "uninitialized")

    async def test_ping_reports_the_sqlite_store_is_reachable(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))
                self.assertTrue(await trips_db.ping_trips_db())
            finally:
                await trips_db.close_trips_db()

        self.assertFalse(await trips_db.ping_trips_db())

    async def test_plan_turns_accumulate_and_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))

                await _save(
                    {
                        "thread_id": "thread-1",
                        "query": "Plan a trip to Kyoto",
                        "answer": "Here is your plan.",
                        "llm_calls": 5,
                        "plan": _plan(),
                    }
                )

                await _save(
                    {
                        "thread_id": "thread-1",
                        "query": "Make it two days longer",
                        "answer": "Updated plan.",
                        "llm_calls": 7,
                        "plan": _plan(estimated_budget="$1,500", duration_label="7 Days"),
                    }
                )

                listed = await trips_db.list_trips(USER)
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["destination"], "Kyoto")
                self.assertEqual(listed[0]["duration_label"], "7 Days")

                trip = await trips_db.get_trip("thread-1", USER)
                self.assertIsNotNone(trip)
                self.assertEqual(trip["plan"]["estimated_budget"], "$1,500")
                self.assertEqual(trip["query"], "Make it two days longer")
                self.assertEqual(trip["llm_calls"], 7)
                for internal in ("user_id", "share_token", "shared_at"):
                    self.assertNotIn(internal, trip)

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

                self.assertTrue(await trips_db.delete_trip("thread-1", USER))
                self.assertIsNone(await trips_db.get_trip("thread-1", USER))
                self.assertFalse(await trips_db.delete_trip("thread-1", USER))
            finally:
                await trips_db.close_trips_db()

    async def test_clarification_before_plan_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))

                await _save(
                    {
                        "thread_id": "thread-3",
                        "query": "Plan a trip to Boston",
                        "answer": "Where are you travelling from?",
                        "response_type": "conversation",
                        "destination": "Boston",
                        "plan": None,
                    }
                )

                drafts = await trips_db.list_trips(USER)
                self.assertEqual(len(drafts), 1)
                self.assertEqual(drafts[0]["status"], "draft")
                self.assertIn("Boston", drafts[0]["title"])

                await _save(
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

                listed = await trips_db.list_trips(USER)
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["status"], "completed")

                trip = await trips_db.get_trip("thread-3", USER)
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
                await _save(
                    {
                        "thread_id": "thread-2",
                        "query": "Plan Kyoto",
                        "answer": "Here is your plan.",
                        "plan": _plan(),
                    }
                )

                await _save(
                    {
                        "thread_id": "thread-2",
                        "query": "What is the weather?",
                        "answer": "Sunny.",
                        "response_type": "conversation",
                        "plan": _plan(estimated_budget="$9,999"),
                    }
                )

                trip = await trips_db.get_trip("thread-2", USER)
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
                await _save(
                    {
                        "thread_id": "thread-chat",
                        "query": "What are the best ramen spots in Tokyo?",
                        "answer": "Here are five spots...",
                        "response_type": "conversation",
                        "destination": "Tokyo",
                        "plan": None,
                    }
                )

                listed = await trips_db.list_trips(USER)
                self.assertEqual(len(listed), 1)
                self.assertEqual(listed[0]["status"], "draft")
                self.assertEqual(
                    listed[0]["title"],
                    "What are the best ramen spots in Tokyo?",
                )

                trip = await trips_db.get_trip("thread-chat", USER)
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
                await _save(payload)
                await _save(payload)

                trip = await trips_db.get_trip("thread-4", USER)
                self.assertEqual(len(trip["messages"]), 2)
            finally:
                await trips_db.close_trips_db()

    async def test_guest_token_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))

                guest = await trips_db.create_guest_user()
                self.assertTrue(guest["token"])
                self.assertTrue(guest["id"].startswith("usr_"))

                user = await trips_db.get_user_by_token(guest["token"])
                self.assertIsNotNone(user)
                self.assertEqual(user["id"], guest["id"])
                self.assertEqual(user["is_guest"], 1)

                self.assertIsNone(await trips_db.get_user_by_token("not-a-token"))

                # The raw token must never be stored.
                async with aiosqlite.connect(str(Path(tmp) / "trips.sqlite")) as conn:
                    cursor = await conn.execute("SELECT token_hash FROM users")
                    stored = (await cursor.fetchone())[0]
                    await cursor.close()
                self.assertEqual(stored, hashlib.sha256(guest["token"].encode()).hexdigest())
                self.assertNotEqual(stored, guest["token"])
            finally:
                await trips_db.close_trips_db()

    async def test_trips_are_scoped_to_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                await trips_db.init_trips_db(str(Path(tmp) / "trips.sqlite"))

                alice = await trips_db.create_guest_user()
                bob = await trips_db.create_guest_user()

                await _save(
                    {
                        "thread_id": "alice-thread",
                        "query": "Plan Kyoto",
                        "answer": "Alice plan",
                        "plan": _plan(),
                    },
                    alice["id"],
                )
                await _save(
                    {
                        "thread_id": "bob-thread",
                        "query": "Plan Rome",
                        "answer": "Bob plan",
                        "plan": _plan(destination_title="Rome"),
                    },
                    bob["id"],
                )

                alice_trips = await trips_db.list_trips(alice["id"])
                bob_trips = await trips_db.list_trips(bob["id"])
                self.assertEqual([t["thread_id"] for t in alice_trips], ["alice-thread"])
                self.assertEqual([t["thread_id"] for t in bob_trips], ["bob-thread"])

                self.assertIsNone(await trips_db.get_trip("alice-thread", bob["id"]))
                self.assertFalse(await trips_db.delete_trip("alice-thread", bob["id"]))
                self.assertIsNotNone(await trips_db.get_trip("alice-thread", alice["id"]))

                # Bob cannot overwrite Alice's trip even with the right thread id.
                await _save(
                    {
                        "thread_id": "alice-thread",
                        "query": "Hijack",
                        "answer": "Hijacked",
                        "plan": _plan(),
                    },
                    bob["id"],
                )
                alice_trip = await trips_db.get_trip("alice-thread", alice["id"])
                self.assertEqual(alice_trip["query"], "Plan Kyoto")
            finally:
                await trips_db.close_trips_db()

    async def test_first_guest_claims_legacy_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                db_path = str(Path(tmp) / "trips.sqlite")
                await trips_db.init_trips_db(db_path)

                await _save(
                    {
                        "thread_id": "legacy-thread",
                        "query": "Old trip",
                        "answer": "Old answer",
                        "plan": _plan(),
                    },
                    "legacy-user",
                )

                async with aiosqlite.connect(db_path) as conn:
                    await conn.execute(
                        "UPDATE trips SET user_id = NULL WHERE thread_id = ?",
                        ("legacy-thread",),
                    )
                    await conn.commit()

                guest = await trips_db.create_guest_user()

                claimed = await trips_db.get_trip("legacy-thread", guest["id"])
                self.assertIsNotNone(claimed)
                listed = await trips_db.list_trips(guest["id"])
                self.assertEqual([t["thread_id"] for t in listed], ["legacy-thread"])
            finally:
                await trips_db.close_trips_db()

    def test_prepare_graph_input_rejects_other_profile(self):
        with self.assertRaises(PermissionError):
            _build_input(
                "hello",
                {"user_id": "alice", "query": "hi"},
                "bob",
            )

    async def test_migrates_old_store_and_synthesizes_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "trips.sqlite")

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

                guest = await trips_db.create_guest_user()
                share_token = await trips_db.create_share_link("legacy", guest["id"])
                self.assertTrue(share_token)
                shared = await trips_db.get_shared_trip(share_token)
                self.assertEqual(shared["plan"]["destination_title"], "Kyoto")
            finally:
                await trips_db.close_trips_db()
