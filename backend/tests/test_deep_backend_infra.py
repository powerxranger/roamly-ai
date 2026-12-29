"""Deep-audit regressions for backend infrastructure and security."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from starlette.requests import Request

import main
from src.clients import checkpointer
from src.clients import destination_images
from src.config.settings import parse_cors_origins
from src.db import search_cache
from src.db import trips as trips_db
from src.graph import runner
from src.mcp_servers import config as mcp_config
from src.mcp_servers.persistent import PersistentMcpServer
from src.utils.rate_limit import SlidingWindowLimiter, client_ip
from src.utils.redaction import redact_secrets


def make_request(headers=None, client=("10.0.0.1", 1234)) -> Request:
    raw_headers = [
        (key.lower().encode(), value.encode())
        for key, value in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": raw_headers,
            "client": client,
        }
    )


class SecurityDeepTests(unittest.TestCase):
    def test_redaction_masks_keys_and_dsn_passwords(self):
        text = (
            "failed url https://mcp.tavily.com/mcp/?tavilyApiKey=SECRET123 "
            "postgresql://user:topsecret@db.example.com/roamly sk-abcdefgh1234"
        )
        redacted = redact_secrets(text)
        self.assertNotIn("SECRET123", redacted)
        self.assertNotIn("topsecret", redacted)
        self.assertNotIn("sk-abcdefgh1234", redacted)
        self.assertIn("tavilyApiKey=[redacted]", redacted)

    def test_error_details_do_not_expose_internal_exception(self):
        status, details = main._travel_error_details(
            RuntimeError("boom https://mcp.tavily.com/?tavilyApiKey=SECRET123")
        )
        self.assertEqual(status, 500)
        self.assertNotIn("SECRET123", str(details))
        self.assertNotIn("raw_error", details)

    def test_child_env_excludes_provider_secrets(self):
        with patch.dict(
            "os.environ",
            {
                "DEEPSEEK_API_KEY": "deep-secret",
                "TAVILY_API_KEY": "tavily-secret",
                "EVAL_API_KEY": "eval-secret",
                "DATABASE_URL": "postgresql://u:p@host/db",
                "PATH": "/usr/bin",
            },
            clear=True,
        ):
            env = mcp_config._child_env(OPENWEATHER_API_KEY="weather-key")
        self.assertEqual(env.get("PATH"), "/usr/bin")
        self.assertEqual(env.get("OPENWEATHER_API_KEY"), "weather-key")
        for key in (
            "DEEPSEEK_API_KEY",
            "TAVILY_API_KEY",
            "EVAL_API_KEY",
            "DATABASE_URL",
        ):
            self.assertNotIn(key, env)

    def test_invalid_forwarded_ips_are_ignored(self):
        request = make_request(
            {
                "x-forwarded-for": "not-an-ip, 203.0.113.9",
                "x-real-ip": "also-not-an-ip",
            },
            client=("10.0.0.1", 1),
        )
        self.assertEqual(client_ip(request), "203.0.113.9")
        only_invalid = make_request(
            {"x-forwarded-for": "garbage", "x-real-ip": "junk"},
            client=("10.0.0.1", 1),
        )
        self.assertEqual(client_ip(only_invalid), "10.0.0.1")

    def test_limiter_evicts_oldest_keys_above_maximum(self):
        limiter = SlidingWindowLimiter()
        from src.utils.rate_limit import RateLimit

        async def run():
            for index in range(4500):
                await limiter.hit(f"key-{index}", RateLimit(5, 600), now=float(index))

        asyncio.run(run())
        self.assertLessEqual(len(limiter._hits), 4096)

    def test_cors_empty_config_is_not_wildcard(self):
        self.assertEqual(parse_cors_origins(None), ["*"])
        self.assertEqual(parse_cors_origins(""), [])
        self.assertEqual(parse_cors_origins(" , "), [])
        self.assertEqual(
            parse_cors_origins("https://a.example, https://b.example"),
            ["https://a.example", "https://b.example"],
        )


class PersistentMcpDeepTests(unittest.TestCase):
    def test_timed_out_call_resets_and_retries_on_new_session(self):
        class _SessionCM:
            def __init__(self):
                self.session = MagicMock()
                self.session.initialize = AsyncMock()
                self.exited = 0

            async def __aenter__(self):
                return self.session

            async def __aexit__(self, *args):
                self.exited += 1
                return False

        cm1, cm2 = _SessionCM(), _SessionCM()

        async def hanging(args):
            await asyncio.sleep(5)

        tool1 = MagicMock()
        tool1.name = "search"
        tool1.ainvoke = hanging
        tool2 = MagicMock()
        tool2.name = "search"
        tool2.ainvoke = AsyncMock(return_value="ok")

        with patch(
            "src.mcp_servers.persistent.MCP_TOOL_TIMEOUT", 0.05
        ), patch(
            "src.mcp_servers.persistent.create_session", side_effect=[cm1, cm2]
        ), patch(
            "src.mcp_servers.persistent.load_mcp_tools",
            side_effect=[[tool1], [tool2]],
        ):
            server = PersistentMcpServer("demo", {"transport": "stdio"})
            result = asyncio.run(server.call("search", {"q": "a"}))

        self.assertEqual(result, "ok")
        self.assertEqual(cm1.exited, 1)


class PersistenceDeepTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        await trips_db.close_trips_db()
        await trips_db.init_trips_db(str(Path(self.tmp.name) / "trips.sqlite"))

    async def asyncTearDown(self):
        await trips_db.close_trips_db()
        self.tmp.cleanup()

    async def test_checkpoint_read_failure_propagates(self):
        graph = MagicMock()
        graph.aget_state = AsyncMock(side_effect=RuntimeError("db down"))
        with self.assertRaises(RuntimeError):
            await runner._load_existing_state(
                graph, {"configurable": {"thread_id": "t-1"}}
            )

    async def test_null_owner_trip_cannot_be_overwritten(self):
        plan = {
            "destination_title": "Rome",
            "origin": "London",
            "duration_label": "3 Days",
            "overview_summary": "Original.",
        }
        await trips_db.save_trip_from_result(
            {
                "thread_id": "legacy-claim",
                "query": "Plan Rome",
                "answer": "Original answer.",
                "plan": plan,
                "response_type": "plan",
                "llm_calls": 1,
            },
            "usr_original",
        )
        conn = trips_db._get_connection()
        await conn.execute(
            "UPDATE trips SET user_id = NULL WHERE thread_id = ?",
            ("legacy-claim",),
        )
        await conn.commit()
        await trips_db.save_trip_from_result(
            {
                "thread_id": "legacy-claim",
                "query": "Hijack",
                "answer": "Overwritten answer.",
                "plan": {**plan, "destination_title": "Paris"},
                "response_type": "plan",
                "llm_calls": 1,
            },
            "usr_attacker",
        )
        cursor = await conn.execute(
            "SELECT answer, plan_json, user_id FROM trips WHERE thread_id = ?",
            ("legacy-claim",),
        )
        row = dict(await cursor.fetchone())
        await cursor.close()
        self.assertEqual(row["answer"], "Original answer.")
        self.assertIn("Rome", row["plan_json"])
        self.assertIsNone(row["user_id"])

    async def test_unshare_with_no_active_links_is_false(self):
        plan = {
            "destination_title": "Rome",
            "origin": "London",
            "duration_label": "3 Days",
            "overview_summary": "Plan.",
        }
        await trips_db.save_trip_from_result(
            {
                "thread_id": "unshare-thread",
                "query": "Plan Rome",
                "answer": "Answer.",
                "plan": plan,
                "response_type": "plan",
                "llm_calls": 1,
            },
            "usr_unshare",
        )
        self.assertFalse(
            await trips_db.revoke_share_link("unshare-thread", "usr_unshare")
        )
        token = await trips_db.create_share_link(
            "unshare-thread", "usr_unshare", plan
        )
        self.assertTrue(token)
        self.assertTrue(
            await trips_db.revoke_share_link("unshare-thread", "usr_unshare")
        )
        self.assertFalse(
            await trips_db.revoke_share_link("unshare-thread", "usr_unshare")
        )


class SearchCacheDeepTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        await search_cache.close_search_cache()

    async def asyncTearDown(self):
        await search_cache.close_search_cache()
        self.tmp.cleanup()

    async def test_concurrent_lazy_init_opens_one_connection(self):
        opened = 0
        real_connect = search_cache.connect_sqlite

        async def counted_connect(path):
            nonlocal opened
            opened += 1
            return await real_connect(path)

        db_path = str(Path(self.tmp.name) / "cache.sqlite")
        with patch.object(
            search_cache, "SEARCH_CACHE_DB_PATH", db_path
        ), patch.object(
            search_cache, "connect_sqlite", side_effect=counted_connect
        ):
            results = await asyncio.gather(
                search_cache.get_cached_search("a", {"query": "a"}),
                search_cache.get_cached_search("b", {"query": "b"}),
            )
        self.assertEqual(results, [None, None])
        self.assertEqual(opened, 1)


class CheckpointerCloseDeepTests(unittest.IsolatedAsyncioTestCase):
    async def test_close_still_closes_sqlite_when_pool_raises(self):
        pool = MagicMock()
        pool.close = AsyncMock(side_effect=RuntimeError("pool close failed"))
        connection = MagicMock()
        connection.close = AsyncMock()
        with patch.object(checkpointer, "_pg_pool", pool), patch.object(
            checkpointer, "_connection", connection
        ), patch.object(checkpointer, "_durable_saver", object()):
            with self.assertRaises(RuntimeError):
                await checkpointer.close_checkpointer()
        connection.close.assert_awaited_once()
        self.assertIsNone(checkpointer._pg_pool)
        self.assertIsNone(checkpointer._connection)
        self.assertIsNone(checkpointer._durable_saver)


class DestinationImageAbuseTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_negative_cache_short_circuits_rapid_repeat_misses(self):
        with patch.object(
            destination_images, "_fetch_sync", return_value=None
        ) as fetch:
            first = await destination_images.fetch_destination_image_details("Nowhere")
            second = await destination_images.fetch_destination_image_details("Nowhere")
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(fetch.call_count, 1)

    async def test_negative_cache_expires_for_retry(self):
        with patch.object(
            destination_images, "NEGATIVE_CACHE_TTL_SECONDS", 0.0
        ), patch.object(
            destination_images, "_fetch_sync", return_value=None
        ) as fetch:
            await destination_images.fetch_destination_image_details("Nowhere")
            await destination_images.fetch_destination_image_details("Nowhere")
        self.assertEqual(fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
