"""Health contract for storage readiness."""

import json
import unittest
from unittest.mock import AsyncMock, patch

import main


def _pings(trips: bool = True, checkpoints: bool = True):
    return (
        patch("main.ping_trips_db", new=AsyncMock(return_value=trips)),
        patch("main.ping_checkpointer", new=AsyncMock(return_value=checkpoints)),
    )


class StorageHealthTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._cache_stats = patch(
            "main.search_cache_stats",
            new=AsyncMock(return_value={"backend": "sqlite", "entries": 3}),
        )
        self._cache_stats.start()
        self.addCleanup(self._cache_stats.stop)

    async def test_ok_when_healthy_and_reports_search_cache(self):
        trips_ping, checkpoints_ping = _pings()
        with patch("main.get_trips_backend", return_value="postgres"), patch(
            "main.get_checkpointer_backend", return_value="postgres"
        ), trips_ping, checkpoints_ping:
            response = await main.health_check()

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.body)
        self.assertEqual(body["cache"], {"backend": "sqlite", "entries": 3})

    async def test_cache_stats_failure_does_not_degrade_health(self):
        trips_ping, checkpoints_ping = _pings()
        with patch("main.get_trips_backend", return_value="postgres"), patch(
            "main.get_checkpointer_backend", return_value="postgres"
        ), trips_ping, checkpoints_ping, patch(
            "main.search_cache_stats",
            new=AsyncMock(side_effect=RuntimeError("cache down")),
        ):
            response = await main.health_check()

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.body)
        self.assertEqual(body["cache"], {"backend": "unknown", "entries": 0})

    async def test_ok_when_both_stores_ping(self):
        trips_ping, checkpoints_ping = _pings()
        with patch("main.get_trips_backend", return_value="sqlite"), patch(
            "main.get_checkpointer_backend", return_value="sqlite"
        ), trips_ping, checkpoints_ping:
            response = await main.health_check()

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["storage"]["trips"], "sqlite")
        self.assertEqual(body["database"], {"trips": True, "checkpoints": True})

    async def test_degraded_when_trip_store_is_uninitialized(self):
        trips_ping, checkpoints_ping = _pings()
        with patch("main.get_trips_backend", return_value="uninitialized"), patch(
            "main.get_checkpointer_backend", return_value="sqlite"
        ), trips_ping, checkpoints_ping:
            response = await main.health_check()

        self.assertEqual(response.status_code, 503)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "degraded")

    async def test_degraded_when_checkpoints_fell_back_to_memory(self):
        trips_ping, checkpoints_ping = _pings()
        with patch("main.get_trips_backend", return_value="sqlite"), patch(
            "main.get_checkpointer_backend", return_value="memory"
        ), trips_ping, checkpoints_ping:
            response = await main.health_check()

        self.assertEqual(response.status_code, 503)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "degraded")

    async def test_degraded_when_trip_ping_fails(self):
        trips_ping, checkpoints_ping = _pings(trips=False)
        with patch("main.get_trips_backend", return_value="postgres"), patch(
            "main.get_checkpointer_backend", return_value="postgres"
        ), trips_ping, checkpoints_ping:
            response = await main.health_check()

        self.assertEqual(response.status_code, 503)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "degraded")
        self.assertEqual(body["database"], {"trips": False, "checkpoints": True})

    async def test_degraded_when_checkpoint_ping_fails(self):
        trips_ping, checkpoints_ping = _pings(checkpoints=False)
        with patch("main.get_trips_backend", return_value="postgres"), patch(
            "main.get_checkpointer_backend", return_value="postgres"
        ), trips_ping, checkpoints_ping:
            response = await main.health_check()

        self.assertEqual(response.status_code, 503)
        body = json.loads(response.body)
        self.assertEqual(body["database"], {"trips": True, "checkpoints": False})


if __name__ == "__main__":
    unittest.main()
