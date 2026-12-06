"""Tests for public, read-only trip sharing."""

import tempfile
import unittest
from pathlib import Path

from src.db import trips as trips_db

USER = "share-user"


def _plan():
    return {
        "destination_title": "Kyoto",
        "origin": "Delhi",
        "duration_label": "5 Days",
        "estimated_budget": "$1,200",
        "overview_summary": "Temples and food.",
        "followup_suggestions": [],
    }


async def _save(thread_id="share-thread", user_id=USER, plan=None):
    await trips_db.save_trip_from_result(
        {
            "thread_id": thread_id,
            "query": "Plan Kyoto",
            "answer": "Here is your plan.",
            "llm_calls": 5,
            "plan": plan if plan is not None else _plan(),
        },
        user_id,
    )


class ShareLinkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        await trips_db.close_trips_db()
        await trips_db.init_trips_db(str(Path(self.tmp.name) / "trips.sqlite"))
        await _save()

    async def asyncTearDown(self):
        await trips_db.close_trips_db()
        self.tmp.cleanup()

    async def test_share_round_trip_and_repeat(self):
        token = await trips_db.create_share_link("share-thread", USER)
        self.assertTrue(token)

        shared = await trips_db.get_shared_trip(token)
        self.assertIsNotNone(shared)
        self.assertEqual(shared["plan"]["destination_title"], "Kyoto")
        self.assertNotIn("user_id", shared)
        self.assertNotIn("messages", shared)

        again = await trips_db.create_share_link("share-thread", USER)
        self.assertEqual(again, token)

    async def test_only_the_owner_can_share(self):
        token = await trips_db.create_share_link("share-thread", "someone-else")
        self.assertIsNone(token)

    async def test_revoke_disables_the_public_link(self):
        token = await trips_db.create_share_link("share-thread", USER)
        self.assertTrue(token)

        self.assertTrue(await trips_db.revoke_share_link("share-thread", USER))
        self.assertIsNone(await trips_db.get_shared_trip(token))

    async def test_planless_conversation_cannot_be_shared(self):
        await _save(thread_id="chat-only", plan=None)
        # Overwrite with a conversation-only save so no plan exists.
        await trips_db.save_trip_from_result(
            {
                "thread_id": "chat-only-2",
                "query": "What is good near the hotel?",
                "answer": "Here are a few places.",
                "response_type": "conversation",
                "plan": None,
            },
            USER,
        )
        self.assertIsNone(
            await trips_db.create_share_link("chat-only-2", USER)
        )

    async def test_unknown_token_returns_none(self):
        self.assertIsNone(await trips_db.get_shared_trip("not-a-token"))


if __name__ == "__main__":
    unittest.main()
