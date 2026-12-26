"""Tests for compact formatting of Tavily search results."""

import json
import unittest

from src.mcp_servers.web_search import format_search_results


class SearchFormattingTests(unittest.TestCase):
    def test_limits_results_and_clips_content(self):
        items = [
            {
                "title": f"Hotel {index}",
                "url": f"https://example.com/{index}",
                "content": "x" * 2000,
            }
            for index in range(8)
        ]
        payload = [{"type": "text", "text": json.dumps({"results": items})}]

        text = format_search_results(payload, max_results=3, max_content_chars=100)

        self.assertIn("1. Hotel 0 (https://example.com/0)", text)
        self.assertIn("3. Hotel 2", text)
        self.assertNotIn("Hotel 3", text)
        self.assertIn("…", text)
        self.assertLess(len(text), 3 * 180)

    def test_includes_answer_summary(self):
        payload = [
            {
                "type": "text",
                "text": json.dumps({"answer": "a" * 500, "results": []}),
            }
        ]

        text = format_search_results(payload, max_content_chars=80)

        self.assertTrue(text.startswith("Summary: "))
        self.assertLessEqual(len(text), len("Summary: ") + 80)

    def test_plain_strings_pass_through(self):
        self.assertEqual(
            format_search_results("Mild climate in July"), "Mild climate in July"
        )
        self.assertEqual(format_search_results(""), "")

    def test_malformed_payload_falls_back_to_clipped_text(self):
        text = format_search_results(
            [{"type": "text", "text": "not json " * 100}],
            max_results=1,
            max_content_chars=50,
        )

        self.assertTrue(text.startswith("not json"))
        self.assertLess(len(text), 300)


if __name__ == "__main__":
    unittest.main()
