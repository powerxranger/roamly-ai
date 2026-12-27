"""Postgres integration tests.

These are skipped unless ``TEST_POSTGRES_URL`` points at a disposable database.
CI provides one through a service container; local SQLite stays the default.
"""

import os
import unittest
import uuid

from src.clients import checkpointer as checkpoint_store
from src.db import trips as trips_db

PG_URL = os.getenv("TEST_POSTGRES_URL")
SKIP_REASON = "TEST_POSTGRES_URL is not set"


def _plan(destination="Kyoto"):
    return {
        "destination_title": destination,
        "origin": "Delhi",
        "duration_label": "5 Days",
        "estimated_budget": "$1,200",
        "overview_summary": "Temples and food.",
        "followup_suggestions": [],
    }


@unittest.skipUnless(PG_URL, SKIP_REASON)
class PostgresTripStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await trips_db.close_trips_db()
        await trips_db.init_trips_db(dsn=PG_URL)
        self.assertEqual(trips_db.get_trips_backend(), "postgres")
        await self._clear()

    async def asyncTearDown(self):
        await self._clear()
        await trips_db.close_trips_db()

    async def _clear(self):
        import psycopg

        async with await psycopg.AsyncConnection.connect(
            PG_URL, autocommit=True
        ) as conn:
            await conn.execute("DELETE FROM trips")
            await conn.execute("DELETE FROM shared_plans")
            await conn.execute("DELETE FROM users")

    async def test_guest_and_trip_round_trip(self):
        guest = await trips_db.create_guest_user()
        self.assertTrue(guest["id"].startswith("usr_"))
        self.assertIsNotNone(await trips_db.get_user_by_token(guest["token"]))

        await trips_db.save_trip_from_result(
            {
                "thread_id": "pg-thread",
                "query": "Plan Kyoto",
                "answer": "Here is your plan.",
                "llm_calls": 5,
                "plan": _plan(),
            },
            guest["id"],
        )

        listed = await trips_db.list_trips(guest["id"])
        self.assertEqual([trip["thread_id"] for trip in listed], ["pg-thread"])

        trip = await trips_db.get_trip("pg-thread", guest["id"])
        self.assertEqual(trip["plan"]["destination_title"], "Kyoto")
        self.assertEqual([m["role"] for m in trip["messages"]], ["user", "assistant"])

        other = await trips_db.create_guest_user()
        self.assertIsNone(await trips_db.get_trip("pg-thread", other["id"]))

        share_token = await trips_db.create_share_link("pg-thread", guest["id"])
        self.assertTrue(share_token)
        shared = await trips_db.get_shared_trip(share_token)
        self.assertIsNotNone(shared)
        self.assertEqual(shared["plan"]["destination_title"], "Kyoto")
        self.assertNotIn("user_id", shared)

        self.assertTrue(await trips_db.revoke_share_link("pg-thread", guest["id"]))
        self.assertIsNone(await trips_db.get_shared_trip(share_token))

        self.assertFalse(await trips_db.delete_trip("pg-thread", other["id"]))
        self.assertTrue(await trips_db.delete_trip("pg-thread", guest["id"]))

    async def test_trip_survives_store_restart(self):
        guest = await trips_db.create_guest_user()
        await trips_db.save_trip_from_result(
            {
                "thread_id": "pg-restart",
                "query": "Plan Kyoto",
                "answer": "Here is your plan.",
                "llm_calls": 5,
                "plan": _plan(),
            },
            guest["id"],
        )

        await trips_db.close_trips_db()
        await trips_db.init_trips_db(dsn=PG_URL)

        trip = await trips_db.get_trip("pg-restart", guest["id"])
        self.assertIsNotNone(trip)
        self.assertEqual(trip["plan"]["destination_title"], "Kyoto")
        self.assertEqual(len(trip["messages"]), 2)

    async def test_reconnects_after_an_idle_connection_is_closed(self):
        self.assertTrue(await trips_db.ping_trips_db())
        guest = await trips_db.create_guest_user()
        self.assertTrue(guest["id"].startswith("usr_"))

        # Neon/PgBouncer can close a connection while the service is idle.
        await trips_db._connection._connection.close()

        self.assertTrue(await trips_db.ping_trips_db())
        again = await trips_db.create_guest_user()
        self.assertTrue(again["id"].startswith("usr_"))
        self.assertNotEqual(again["id"], guest["id"])


@unittest.skipUnless(PG_URL, SKIP_REASON)
class PostgresCheckpointerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await checkpoint_store.close_checkpointer()

    async def asyncTearDown(self):
        await checkpoint_store.close_checkpointer()

    def _build_graph(self):
        from typing import TypedDict

        from langgraph.graph import END, START, StateGraph

        class State(TypedDict):
            count: int

        def increment(state: State) -> dict:
            return {"count": state["count"] + 1}

        builder = StateGraph(State)
        builder.add_node("increment", increment)
        builder.add_edge(START, "increment")
        builder.add_edge("increment", END)

        return builder.compile(checkpointer=checkpoint_store.get_checkpointer())

    async def test_threads_survive_saver_restart(self):
        thread_id = f"pg-checkpoint-{uuid.uuid4().hex}"
        config = {"configurable": {"thread_id": thread_id}}

        await checkpoint_store.init_checkpointer(dsn=PG_URL)
        self.assertTrue(checkpoint_store.is_durable())
        self.assertEqual(checkpoint_store.get_checkpointer_backend(), "postgres")
        self.assertTrue(await checkpoint_store.ping_checkpointer())
        first = self._build_graph()
        await first.ainvoke({"count": 0}, config)
        snapshot = await first.aget_state(config)
        self.assertEqual(snapshot.values["count"], 1)

        await checkpoint_store.close_checkpointer()
        await checkpoint_store.init_checkpointer(dsn=PG_URL)

        second = self._build_graph()
        restored = await second.aget_state(config)
        self.assertEqual(restored.values["count"], 1)


if __name__ == "__main__":
    unittest.main()
