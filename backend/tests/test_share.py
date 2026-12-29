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


async def _save(
    thread_id="share-thread",
    user_id=USER,
    plan=None,
    query="Plan Kyoto",
    answer="Here is your plan.",
):
    await trips_db.save_trip_from_result(
        {
            "thread_id": thread_id,
            "query": query,
            "answer": answer,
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

    async def test_shared_snapshot_stays_frozen_after_trip_is_edited(self):
        original = _plan()
        token_a = await trips_db.create_share_link("share-thread", USER, original)
        self.assertTrue(token_a)

        edited = {
            **_plan(),
            "destination_title": "Kyoto & Nara",
            "duration_label": "7 Days",
        }
        await _save(
            plan=edited,
            query="Make it 7 days and add Nara",
            answer="Updated plan with Nara.",
        )

        shared_a = await trips_db.get_shared_trip(token_a)
        self.assertEqual(shared_a["plan"]["destination_title"], "Kyoto")
        self.assertEqual(shared_a["plan"]["duration_label"], "5 Days")
        self.assertEqual(shared_a["query"], "Plan Kyoto")

        # Re-sharing the original plan reuses its existing snapshot token.
        self.assertEqual(
            await trips_db.create_share_link("share-thread", USER, original),
            token_a,
        )

        # Sharing the edited plan creates a separate snapshot token.
        token_b = await trips_db.create_share_link("share-thread", USER, edited)
        self.assertTrue(token_b)
        self.assertNotEqual(token_b, token_a)
        shared_b = await trips_db.get_shared_trip(token_b)
        self.assertEqual(shared_b["plan"]["destination_title"], "Kyoto & Nara")
        self.assertEqual(shared_b["duration_label"], "7 Days")
        self.assertEqual(shared_b["query"], "Make it 7 days and add Nara")
        self.assertEqual(shared_b["answer"], "Updated plan with Nara.")

    async def test_share_matches_plan_after_javascript_number_round_trip(self):
        plan = {
            **_plan(),
            "budget_items": [
                {"type": "stays", "label": "stays", "amount": 2400.0},
                {"type": "food", "label": "food", "amount": 1500.0},
            ],
        }
        await _save(plan=plan)

        # The browser receives JSON numbers and re-serialises 2400.0 as 2400.
        requested = {
            **plan,
            "budget_items": [
                {"type": "stays", "label": "stays", "amount": 2400},
                {"type": "food", "label": "food", "amount": 1500},
            ],
        }
        token = await trips_db.create_share_link("share-thread", USER, requested)
        self.assertTrue(token)

        shared = await trips_db.get_shared_trip(token)
        self.assertIsNotNone(shared)
        self.assertEqual(shared["plan"]["budget_items"][0]["amount"], 2400.0)

    async def test_unknown_plan_cannot_be_shared(self):
        token = await trips_db.create_share_link(
            "share-thread", USER, {"destination_title": "Somewhere else"}
        )
        self.assertIsNone(token)

    async def test_legacy_trip_share_token_still_resolves(self):
        conn = trips_db._get_connection()
        await conn.execute(
            "UPDATE trips SET share_token = ? WHERE thread_id = ?",
            ("legacy-token", "share-thread"),
        )
        await conn.commit()

        shared = await trips_db.get_shared_trip("legacy-token")
        self.assertIsNotNone(shared)
        self.assertEqual(shared["plan"]["destination_title"], "Kyoto")

    async def test_lists_snapshots_and_revokes_one_link(self):
        original = _plan()
        edited = {
            **_plan(),
            "destination_title": "Kyoto & Nara",
            "duration_label": "7 Days",
        }
        token_a = await trips_db.create_share_link("share-thread", USER, original)
        await _save(plan=edited, query="Add Nara", answer="Updated plan.")
        token_b = await trips_db.create_share_link("share-thread", USER, edited)

        links = await trips_db.list_share_links("share-thread", USER)
        self.assertIsNotNone(links)
        self.assertEqual({link["token"] for link in links}, {token_a, token_b})
        self.assertEqual(
            {link["destination"] for link in links}, {"Kyoto", "Kyoto & Nara"}
        )
        self.assertIsNone(await trips_db.list_share_links("share-thread", "other"))

        self.assertFalse(
            await trips_db.revoke_share_token("share-thread", "other", token_a)
        )
        self.assertTrue(
            await trips_db.revoke_share_token("share-thread", USER, token_a)
        )
        self.assertIsNone(await trips_db.get_shared_trip(token_a))
        self.assertIsNotNone(await trips_db.get_shared_trip(token_b))

        remaining = await trips_db.list_share_links("share-thread", USER)
        self.assertEqual([link["token"] for link in remaining], [token_b])

    async def test_only_the_owner_can_share(self):
        token = await trips_db.create_share_link("share-thread", "someone-else")
        self.assertIsNone(token)

        token = await trips_db.create_share_link(
            "share-thread", "someone-else", _plan()
        )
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
