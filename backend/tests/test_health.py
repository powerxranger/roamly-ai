"""Health contract for storage readiness."""

import json
import unittest
from unittest.mock import patch

import main


class StorageHealthTests(unittest.IsolatedAsyncioTestCase):
    async def test_ok_when_both_stores_are_initialized(self):
        with patch("main.get_trips_backend", return_value="sqlite"), patch(
            "main.get_checkpointer_backend", return_value="sqlite"
        ):
            response = await main.health_check()

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["storage"]["trips"], "sqlite")

    async def test_degraded_when_trip_store_is_uninitialized(self):
        with patch("main.get_trips_backend", return_value="uninitialized"), patch(
            "main.get_checkpointer_backend", return_value="sqlite"
        ):
            response = await main.health_check()

        self.assertEqual(response.status_code, 503)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "degraded")

    async def test_degraded_when_checkpoints_fell_back_to_memory(self):
        with patch("main.get_trips_backend", return_value="sqlite"), patch(
            "main.get_checkpointer_backend", return_value="memory"
        ):
            response = await main.health_check()

        self.assertEqual(response.status_code, 503)
        body = json.loads(response.body)
        self.assertEqual(body["status"], "degraded")


if __name__ == "__main__":
    unittest.main()
