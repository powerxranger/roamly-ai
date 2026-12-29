"""Regression tests for issues found in the backend audit."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

import main
from src.agents import advice as advice_agent
from src.agents import itinerary as itinerary_agent
from src.agents import router as router_agent
from src.clients import checkpointer, destination_images
from src.db import search_cache, trips as trips_db
from src.graph.runner import _build_input
from src.graph.state import initial_state
from src.mcp_servers.persistent import PersistentMcpServer
from src.models.trip import Advice, Intent
from src.utils import rate_limit
from src.utils.rate_limit import (
    RateLimitExceeded,
    charge_plan_quota,
    planning_limiter,
)


class _StructuredLLM:
    def __init__(self, response):
        self.response = response
        self.prompts: list[str] = []

    async def ainvoke(self, messages):
        self.prompts.append("\n".join(str(getattr(m, "content", "")) for m in messages))
        return self.response


class PlanningQuotaAtomicityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await planning_limiter.reset()

    async def asyncTearDown(self):
        await planning_limiter.reset()

    async def test_rejected_guest_requests_do_not_consume_global_quota(self):
        with patch.object(rate_limit, "RATE_LIMIT_PLAN_GUEST_BURST", 1), patch.object(
            rate_limit, "RATE_LIMIT_PLAN_GUEST_DAILY", 100
        ), patch.object(rate_limit, "RATE_LIMIT_PLAN_GLOBAL_DAILY", 3):
            await charge_plan_quota("user-1")
            for _ in range(2):
                with self.assertRaises(RateLimitExceeded):
                    await charge_plan_quota("user-1")

            await charge_plan_quota("user-2")
            await charge_plan_quota("user-3")
            with self.assertRaises(RateLimitExceeded) as caught:
                await charge_plan_quota("user-4")

        self.assertIn("daily planning budget", caught.exception.message)


class RouterPreservationTests(unittest.IsolatedAsyncioTestCase):
    async def test_followup_preserves_trip_context(self):
        response = Intent(
            intent_type="change_hotels",
            destination="Kyoto",
            origin="Delhi",
            needs_hotels=True,
            needs_itinerary=False,
            timeline_precision="unspecified",
        )
        llm = _StructuredLLM(response)
        state = {
            "query": "Switch to a boutique hotel",
            "messages": [],
            "destination": "Kyoto",
            "origin": "Delhi",
            "travel_dates": "April",
            "flights": "train",
            "hotels": "old stay",
            "weather": "mild",
            "itinerary_text": "Day 1",
            "intent": {
                "intent_type": "new_trip",
                "currency_code": "EUR",
                "arrival_city": "Kyoto",
                "return_city": "Osaka",
                "primary_city": "Kyoto",
                "duration_days": 7,
                "timeline_precision": "month",
            },
        }
        with patch.object(
            router_agent, "get_structured_llm", return_value=llm
        ):
            result = await router_agent.classify_intent(state)

        intent = result["intent"]
        self.assertEqual(intent["currency_code"], "EUR")
        self.assertEqual(intent["arrival_city"], "Kyoto")
        self.assertEqual(intent["return_city"], "Osaka")
        self.assertEqual(intent["primary_city"], "Kyoto")
        self.assertEqual(intent["duration_days"], 7)
        self.assertEqual(intent["timeline_precision"], "month")
        self.assertEqual(intent["travel_dates"], "April")
        self.assertTrue(intent["needs_itinerary"])
        self.assertEqual(result["destination"], "Kyoto")
        self.assertEqual(result["travel_dates"], "April")

    async def test_side_question_does_not_overwrite_trip_destination(self):
        response = Intent(intent_type="question", destination="Rome")
        llm = _StructuredLLM(response)
        state = {
            "query": "What are the best food spots in Rome?",
            "messages": [],
            "destination": "Tokyo",
            "origin": "Delhi",
            "travel_dates": "April",
            "intent": {
                "currency_code": "JPY",
                "primary_city": "Tokyo",
                "timeline_precision": "month",
            },
        }
        with patch.object(
            router_agent, "get_structured_llm", return_value=llm
        ):
            result = await router_agent.classify_intent(state)

        self.assertEqual(result["destination"], "Tokyo")
        self.assertEqual(result["origin"], "Delhi")
        self.assertEqual(result["travel_dates"], "April")
        self.assertEqual(result["intent"]["destination"], "Rome")

    async def test_change_transit_reruns_itinerary(self):
        response = Intent(
            intent_type="change_transit",
            destination="Kyoto",
            needs_flights=True,
            needs_itinerary=False,
        )
        llm = _StructuredLLM(response)
        state = {
            "query": "Switch to the train",
            "messages": [],
            "destination": "Kyoto",
            "origin": "Tokyo",
            "flights": "flight",
            "itinerary_text": "Day 1",
            "intent": {"duration_days": 3},
        }
        with patch.object(
            router_agent, "get_structured_llm", return_value=llm
        ):
            result = await router_agent.classify_intent(state)

        self.assertTrue(result["intent"]["needs_itinerary"])


class BudgetScopeTests(unittest.TestCase):
    def test_unspecified_scope_is_enforced_as_party_total(self):
        self.assertEqual(
            itinerary_agent._cap_for_budget_scope("unspecified", 2000.0, None),
            2000.0,
        )

    def test_per_person_without_count_assumes_one_traveler(self):
        self.assertEqual(
            itinerary_agent._cap_for_budget_scope("per_person", 2000.0, None),
            2000.0,
        )
        self.assertEqual(
            itinerary_agent._cap_for_budget_scope("per_person", 6000.0, 3),
            2000.0,
        )


class AdviceDestinationTests(unittest.IsolatedAsyncioTestCase):
    async def test_side_question_answers_about_asked_place(self):
        llm = _StructuredLLM(Advice(answer="Try Trastevere.", followup_suggestions=[]))
        with patch.object(
            advice_agent, "tavily_mcp_search", new=AsyncMock(return_value=None)
        ), patch.object(
            advice_agent, "get_structured_llm", return_value=llm
        ):
            result = await advice_agent.answer_question(
                {
                    "query": "What are the best food spots in Rome?",
                    "destination": "Tokyo",
                    "intent": {"destination": "Rome"},
                    "itinerary_days": [],
                }
            )

        self.assertIn("Rome", llm.prompts[0])
        self.assertEqual(result["followup_suggestions"], [])


class HistoryAndOwnershipTests(unittest.TestCase):
    def test_first_message_is_recorded_in_history(self):
        state = initial_state("Plan a trip to Kyoto", "user-1")
        self.assertEqual(state["history"], ["Plan a trip to Kyoto"])

    def test_unowned_legacy_state_is_rejected(self):
        with self.assertRaises(PermissionError):
            _build_input("hello", {"query": "old trip"}, "user-2")


class PersistentMcpConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_call_waits_for_sibling_before_resetting_session(self):
        class _SessionCM:
            def __init__(self):
                self.session = MagicMock()
                self.session.initialize = AsyncMock()
                self.entered = 0
                self.exited = 0

            async def __aenter__(self):
                self.entered += 1
                return self.session

            async def __aexit__(self, *args):
                self.exited += 1
                return False

        sibling_started = asyncio.Event()
        release_sibling = asyncio.Event()

        cm1 = _SessionCM()
        cm2 = _SessionCM()

        async def first_tool(args):
            if args["q"] == "fail":
                await sibling_started.wait()
                raise RuntimeError("tool failed")
            sibling_started.set()
            await release_sibling.wait()
            return "sibling-ok"

        first = MagicMock()
        first.name = "search"
        first.ainvoke = AsyncMock(side_effect=first_tool)
        retry = MagicMock()
        retry.name = "search"
        retry.ainvoke = AsyncMock(return_value="retry-ok")

        with patch(
            "src.mcp_servers.persistent.create_session", side_effect=[cm1, cm2]
        ), patch(
            "src.mcp_servers.persistent.load_mcp_tools",
            side_effect=[[first], [retry]],
        ):
            server = PersistentMcpServer("demo", {"transport": "stdio"})
            sibling = asyncio.create_task(server.call("search", {"q": "sibling"}))
            await sibling_started.wait()
            failing = asyncio.create_task(server.call("search", {"q": "fail"}))
            await asyncio.sleep(0.02)
            self.assertEqual(cm1.exited, 0)
            release_sibling.set()
            sibling_result, retry_result = await asyncio.gather(sibling, failing)
            await server.close()

        self.assertEqual(sibling_result, "sibling-ok")
        self.assertEqual(retry_result, "retry-ok")
        self.assertEqual(cm1.exited, 1)
        self.assertEqual(cm2.exited, 1)


class DestinationImageRobustnessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        destination_images._cache.clear()
        destination_images._negative_cache.clear()
        destination_images._inflight.clear()

    async def asyncTearDown(self):
        for task in list(destination_images._inflight.values()):
            task.cancel()
        destination_images._inflight.clear()
        destination_images._cache.clear()
        destination_images._negative_cache.clear()

    async def test_qualified_place_is_looked_up_with_qualifier(self):
        destination_images._cache.clear()
        calls: list[dict] = []

        def fake_wiki(params):
            calls.append(params)
            return {"query": {"pages": []}}

        with patch.object(destination_images, "_wiki_get", side_effect=fake_wiki):
            self.assertIsNone(destination_images._fetch_sync("Paris, Texas"))

        titles = [call.get("titles") for call in calls if call.get("titles")]
        self.assertIn("Paris, Texas", titles)

    async def test_concurrent_requests_share_one_lookup(self):
        destination_images._cache.clear()
        destination_images._inflight.clear()
        image = {
            "url": "https://example.com/x.jpg",
            "alt": "Jaipur",
            "credit": "Wikimedia Commons",
            "credit_url": "https://commons.wikimedia.org/wiki/File:X.jpg",
        }
        fetch = MagicMock(return_value=image)
        with patch.object(destination_images, "_fetch_sync", new=fetch):
            first, second = await asyncio.gather(
                destination_images.fetch_destination_image_details("Jaipur"),
                destination_images.fetch_destination_image_details(" jaipur "),
            )

        self.assertEqual(first, image)
        self.assertEqual(second, image)
        self.assertEqual(fetch.call_count, 1)


class SearchCacheTtlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        await search_cache.init_search_cache(
            db_path=str(Path(self.tmp.name) / "cache.sqlite")
        )

    async def asyncTearDown(self):
        await search_cache.close_search_cache()
        self.tmp.cleanup()

    async def test_short_caller_ttl_does_not_read_longer_entry(self):
        fixed = time.time()
        with patch.object(search_cache.time, "time", return_value=fixed):
            await search_cache.set_cached_search(
                "weather Rome", {"query": "weather Rome"}, {"ok": True}, ttl_hours=168
            )
        with patch.object(search_cache.time, "time", return_value=fixed + 100 * 3600):
            self.assertIsNone(
                await search_cache.get_cached_search(
                    "weather Rome", {"query": "weather Rome"}, ttl_hours=72
                )
            )
            self.assertEqual(
                await search_cache.get_cached_search(
                    "weather Rome", {"query": "weather Rome"}, ttl_hours=168
                ),
                {"ok": True},
            )

    async def test_failed_init_can_retry_after_cooldown(self):
        await search_cache.close_search_cache()
        with patch.object(
            search_cache,
            "connect_sqlite",
            new=AsyncMock(side_effect=RuntimeError("disk unavailable")),
        ):
            self.assertIsNone(
                await search_cache.init_search_cache(db_path="unused.sqlite")
            )
            self.assertGreater(search_cache._retry_after, 0)


class TranscriptAndSnapshotTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        await trips_db.close_trips_db()
        await trips_db.init_trips_db(str(Path(self.tmp.name) / "trips.sqlite"))

    async def asyncTearDown(self):
        await trips_db.close_trips_db()
        self.tmp.cleanup()

    async def test_transcript_keeps_suggestions_and_source(self):
        plan = {
            "destination_title": "Kyoto",
            "origin": "Delhi",
            "duration_label": "3 Days",
            "estimated_budget": "$500",
            "overview_summary": "Temples.",
            "followup_suggestions": [],
        }
        await trips_db.save_trip_from_result(
            {
                "thread_id": "thread-msg",
                "query": "Best food in Kyoto?",
                "answer": "Try Nishiki.",
                "response_type": "conversation",
                "followup_suggestions": ["Add a day trip"],
                "source": "live_search",
                "answer_source": "live_search",
                "llm_calls": 1,
            },
            "user-1",
        )
        # A plan trip is needed because conversation-only rows are draft rows;
        # verify the stored assistant turn directly through get_trip.
        await trips_db.save_trip_from_result(
            {
                "thread_id": "thread-plan",
                "query": "Plan Kyoto",
                "answer": "Here is your plan.",
                "plan": plan,
                "response_type": "plan",
                "followup_suggestions": ["Add Nara"],
                "source": "model_knowledge",
                "llm_calls": 2,
            },
            "user-1",
        )
        trip = await trips_db.get_trip("thread-plan", "user-1")
        assistant = trip["messages"][-1]
        self.assertEqual(assistant["followup_suggestions"], ["Add Nara"])
        self.assertEqual(assistant["source"], "model_knowledge")

    async def test_shared_snapshot_hides_thread_id(self):
        plan = {
            "destination_title": "Kyoto",
            "origin": "Delhi",
            "duration_label": "3 Days",
            "estimated_budget": "$500",
            "overview_summary": "Temples.",
        }
        await trips_db.save_trip_from_result(
            {
                "thread_id": "thread-share",
                "query": "Plan Kyoto",
                "answer": "Here.",
                "plan": plan,
                "response_type": "plan",
                "llm_calls": 1,
            },
            "user-1",
        )
        token = await trips_db.create_share_link("thread-share", "user-1", plan)
        shared = await trips_db.get_shared_trip(token)
        self.assertNotIn("thread_id", shared)


class EvalAuthTests(unittest.TestCase):
    def test_non_ascii_eval_key_is_rejected_not_500(self):
        with patch.object(main, "EVAL_API_KEY", "secret"):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(main.require_eval_key(x_eval_key="é"))
        self.assertEqual(ctx.exception.status_code, 401)


class CheckpointerPingTests(unittest.IsolatedAsyncioTestCase):
    async def test_sqlite_ping_does_not_rollback_shared_connection(self):
        cursor = MagicMock()
        cursor.fetchone = AsyncMock()
        cursor.close = AsyncMock()
        connection = MagicMock()
        connection.execute = AsyncMock(return_value=cursor)
        connection.rollback = AsyncMock()
        with patch.object(checkpointer, "_connection", connection), patch.object(
            checkpointer, "_pg_pool", None
        ):
            self.assertTrue(await checkpointer.ping_checkpointer())
        connection.rollback.assert_not_awaited()


class WeatherTimeoutTests(unittest.TestCase):
    def test_openweather_requests_pass_timeout(self):
        from src.mcp_servers import weather_server

        response = MagicMock(status_code=200)
        response.json.return_value = {"list": []}
        with patch.object(weather_server.requests, "get", return_value=response) as get:
            weather_server.get_forecast("Paris")

        self.assertEqual(get.call_args.kwargs["timeout"], weather_server.REQUEST_TIMEOUT)


if __name__ == "__main__":
    unittest.main()
