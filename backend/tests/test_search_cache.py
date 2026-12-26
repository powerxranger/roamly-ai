"""Tests for the persistent Tavily search cache."""

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from src.db import search_cache
from src.mcp_servers import web_search

NORMAL = [{"type": "text", "text": '{"results":[{"title":"Rome hotels"}]}'}]
NORMAL_FAST = [{"type": "text", "text": '{"results":[{"title":"Rome hotels fast"}]}'}]
ERROR_PAYLOAD = [
    {"type": "text", "text": '{"error":"Search failed","status":432}'}
]


class SearchCacheTests(unittest.TestCase):
    def run_scenario(self, scenario) -> None:
        async def runner() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    await search_cache.init_search_cache(
                        db_path=str(Path(tmp) / "search_cache.sqlite")
                    )
                    await scenario()
                finally:
                    await search_cache.close_search_cache()

        asyncio.run(runner())

    def test_repeated_search_returns_cached_result(self) -> None:
        call = AsyncMock(return_value=NORMAL)

        async def scenario() -> None:
            with patch.object(web_search._server, "call", new=call):
                first = await web_search.tavily_mcp_search("Rome hotels")
                second = await web_search.tavily_mcp_search("  rome   HOTELS ")

            self.assertEqual(first, NORMAL)
            self.assertEqual(second, NORMAL)
            self.assertEqual(call.await_count, 1)

        self.run_scenario(scenario)

    def test_different_options_are_not_shared(self) -> None:
        async def fake_call(tool_name, payload):
            if payload.get("search_depth") == "fast":
                return NORMAL_FAST
            return NORMAL

        call = AsyncMock(side_effect=fake_call)

        async def scenario() -> None:
            with patch.object(web_search._server, "call", new=call):
                default = await web_search.tavily_mcp_search("Rome hotels")
                fast = await web_search.tavily_mcp_search(
                    "Rome hotels", search_depth="fast"
                )

            self.assertEqual(default, NORMAL)
            self.assertEqual(fast, NORMAL_FAST)
            self.assertEqual(call.await_count, 2)

        self.run_scenario(scenario)

    def test_error_payload_is_never_cached(self) -> None:
        call = AsyncMock(side_effect=[ERROR_PAYLOAD, NORMAL, NORMAL])

        async def scenario() -> None:
            with patch.object(web_search._server, "call", new=call):
                with self.assertRaises(RuntimeError):
                    await web_search.tavily_mcp_search("Rome hotels")
                second = await web_search.tavily_mcp_search("Rome hotels")

            self.assertEqual(second, NORMAL)
            self.assertEqual(call.await_count, 2)

        self.run_scenario(scenario)

    def test_expired_entry_is_refetched(self) -> None:
        call = AsyncMock(return_value=NORMAL)

        async def scenario() -> None:
            with patch.object(web_search._server, "call", new=call):
                await web_search.tavily_mcp_search("Rome hotels", cache_ttl_hours=1)
                with patch(
                    "src.db.search_cache.time.time",
                    return_value=time.time() + 7200,
                ):
                    await web_search.tavily_mcp_search("Rome hotels")

            self.assertEqual(call.await_count, 2)

        self.run_scenario(scenario)

    def test_skip_cache_bypasses_read_and_write(self) -> None:
        call = AsyncMock(return_value=NORMAL)

        async def scenario() -> None:
            with patch.object(web_search._server, "call", new=call):
                await web_search.tavily_mcp_search("Rome hotels", skip_cache=True)
                await web_search.tavily_mcp_search("Rome hotels", skip_cache=True)
                cached = await search_cache.get_cached_search(
                    "Rome hotels", {"query": "Rome hotels"}
                )

            self.assertEqual(call.await_count, 2)
            self.assertIsNone(cached)

        self.run_scenario(scenario)

    def test_zero_ttl_disables_cache(self) -> None:
        call = AsyncMock(return_value=NORMAL)

        async def scenario() -> None:
            with patch.object(web_search._server, "call", new=call):
                await web_search.tavily_mcp_search("Rome hotels", cache_ttl_hours=0)
                await web_search.tavily_mcp_search("Rome hotels", cache_ttl_hours=0)

            self.assertEqual(call.await_count, 2)

        self.run_scenario(scenario)

    def test_stats_report_backend_and_unexpired_entries(self) -> None:
        call = AsyncMock(return_value=NORMAL)

        async def scenario() -> None:
            self.assertEqual(
                await search_cache.search_cache_stats(),
                {"backend": "sqlite", "entries": 0, "essentials_entries": 0},
            )
            with patch.object(web_search._server, "call", new=call):
                await web_search.tavily_mcp_search("Rome hotels")
                await web_search.tavily_mcp_search("Rome restaurants")
            self.assertEqual(
                await search_cache.search_cache_stats(),
                {"backend": "sqlite", "entries": 2, "essentials_entries": 0},
            )
            # Expired entries drop out of the reported count.
            with patch(
                "src.db.search_cache.time.time",
                return_value=time.time() + 10 * 86400,
            ):
                self.assertEqual(
                    await search_cache.search_cache_stats(),
                    {"backend": "sqlite", "entries": 0, "essentials_entries": 0},
                )

        self.run_scenario(scenario)

    def test_essentials_cache_roundtrip_normalization_and_expiry(self) -> None:
        async def scenario() -> None:
            self.assertIsNone(await search_cache.get_cached_essentials("Kyoto, Japan"))
            payload = {
                "country_code": "JP",
                "phrases": [{"local": "こんにちは", "english": "Hello"}],
                "researched_on": "2026-12-26",
            }
            await search_cache.set_cached_essentials("Kyoto, Japan", payload)
            self.assertEqual(
                await search_cache.get_cached_essentials("  kyoto,   JAPAN "), payload
            )
            stats = await search_cache.search_cache_stats()
            self.assertEqual(stats["essentials_entries"], 1)

            future = time.time() + 40 * 86400
            with patch("src.db.search_cache.time.time", return_value=future):
                self.assertIsNone(
                    await search_cache.get_cached_essentials("Kyoto, Japan")
                )

            await search_cache.set_cached_essentials(
                "Rome", {"country_code": "IT"}, ttl_hours=0
            )
            self.assertIsNone(await search_cache.get_cached_essentials("Rome"))

        self.run_scenario(scenario)

    def test_cache_outage_never_breaks_search(self) -> None:
        call = AsyncMock(return_value=NORMAL)

        async def scenario() -> None:
            with patch.object(
                search_cache,
                "connect_sqlite",
                new=AsyncMock(side_effect=RuntimeError("disk unavailable")),
            ):
                await search_cache.close_search_cache()
                conn = await search_cache.init_search_cache(
                    db_path="unused.sqlite"
                )
                self.assertIsNone(conn)
                self.assertIsNone(
                    await search_cache.get_cached_search("q", {"query": "q"})
                )
                await search_cache.set_cached_search("q", {"query": "q"}, NORMAL)

            with patch.object(web_search._server, "call", new=call):
                result = await web_search.tavily_mcp_search("Rome hotels")
            self.assertEqual(result, NORMAL)
            self.assertEqual(call.await_count, 1)

        self.run_scenario(scenario)


if __name__ == "__main__":
    unittest.main()
