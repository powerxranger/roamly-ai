"""Tests for detecting Tavily error payloads instead of treating them as results."""

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.mcp_servers.web_search import _tavily_error_message, tavily_mcp_search

USAGE_LIMIT_PAYLOAD = [
    {
        "type": "text",
        "text": (
            '{"error":"Search failed","status":432,"detail":{"error":"This request '
            'exceeds your plan\'s set usage limit. Please upgrade your plan or contact '
            'support@tavily.com"},"documentation":"https://docs.tavily.com"}'
        ),
        "id": "call-1",
    }
]

NORMAL_PAYLOAD = [
    {
        "type": "text",
        "text": '{"results":[{"title":"Rome weather in May","url":"https://example.com"}]}',
        "id": "call-2",
    }
]


class SearchErrorDetectionTests(unittest.TestCase):
    def setUp(self):
        # Keep these payload tests independent of the persistent search cache.
        self._get = patch(
            "src.mcp_servers.web_search.get_cached_search",
            new=AsyncMock(return_value=None),
        )
        self._set = patch(
            "src.mcp_servers.web_search.set_cached_search",
            new=AsyncMock(return_value=None),
        )
        self._get.start()
        self._set.start()
        self.addCleanup(self._get.stop)
        self.addCleanup(self._set.stop)

    def test_usage_limit_payload_is_detected(self):
        message = _tavily_error_message(USAGE_LIMIT_PAYLOAD)
        self.assertIsNotNone(message)
        self.assertIn("Search failed", message)
        self.assertIn("432", message)

    def test_normal_results_are_not_errors(self):
        self.assertIsNone(_tavily_error_message(NORMAL_PAYLOAD))
        self.assertIsNone(_tavily_error_message([{"type": "text", "text": "Sunny in Rome"}]))
        self.assertIsNone(_tavily_error_message(""))
        self.assertIsNone(_tavily_error_message([]))

    def test_error_dict_payload_is_detected(self):
        self.assertIsNotNone(_tavily_error_message({"error": "Search failed", "status": 429}))

    def test_tavily_search_raises_on_error_payload(self):
        with patch(
            "src.mcp_servers.web_search._server.call",
            new=AsyncMock(return_value=USAGE_LIMIT_PAYLOAD),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                asyncio.run(tavily_mcp_search("rome weather"))
        self.assertIn("Tavily search unavailable", str(ctx.exception))

    def test_tavily_search_returns_normal_results(self):
        with patch(
            "src.mcp_servers.web_search._server.call",
            new=AsyncMock(return_value=NORMAL_PAYLOAD),
        ):
            result = asyncio.run(tavily_mcp_search("rome weather"))
        self.assertEqual(result, NORMAL_PAYLOAD)


if __name__ == "__main__":
    unittest.main()
