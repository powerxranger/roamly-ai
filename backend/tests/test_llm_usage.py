"""Tests for per-request LLM token accounting."""

import unittest
from uuid import uuid4

from src.utils.llm_usage import UsageTracker


class _Message:
    def __init__(self, usage_metadata=None):
        self.usage_metadata = usage_metadata


class _Generation:
    def __init__(self, usage_metadata=None):
        self.message = _Message(usage_metadata)


class _Result:
    def __init__(self, generations=None, llm_output=None):
        self.generations = generations if generations is not None else [[]]
        self.llm_output = llm_output


class UsageTrackerTests(unittest.TestCase):
    def test_openai_style_usage_accumulates_by_graph_node(self):
        tracker = UsageTracker()
        run_a, run_b = uuid4(), uuid4()

        tracker.on_llm_start(
            {}, [], run_id=run_a, metadata={"langgraph_node": "router"}
        )
        tracker.on_llm_end(
            _Result(
                llm_output={
                    "token_usage": {
                        "prompt_tokens": 120,
                        "completion_tokens": 30,
                        "prompt_tokens_details": {"cached_tokens": 40},
                    },
                    "model_name": "deepseek-flash",
                }
            ),
            run_id=run_a,
        )

        tracker.on_llm_start(
            {}, [], run_id=run_b, metadata={"langgraph_node": "itinerary"}
        )
        tracker.on_llm_end(
            _Result(
                llm_output={
                    "token_usage": {"prompt_tokens": 1000, "completion_tokens": 400},
                    "model_name": "deepseek-flash",
                }
            ),
            run_id=run_b,
        )

        data = tracker.to_dict()
        self.assertEqual(data["prompt_tokens"], 1120)
        self.assertEqual(data["completion_tokens"], 430)
        self.assertEqual(data["total_tokens"], 1550)
        self.assertEqual(data["cached_tokens"], 40)
        self.assertEqual(data["llm_calls"], 2)
        self.assertEqual(data["model"], "deepseek-flash")
        self.assertEqual(
            data["by_node"]["router"],
            {"prompt_tokens": 120, "completion_tokens": 30},
        )
        self.assertEqual(
            data["by_node"]["itinerary"],
            {"prompt_tokens": 1000, "completion_tokens": 400},
        )

    def test_message_usage_metadata_is_supported(self):
        tracker = UsageTracker()
        run_id = uuid4()
        tracker.on_llm_start({}, [], run_id=run_id)
        tracker.on_llm_end(
            _Result(
                [
                    [
                        _Generation(
                            {
                                "input_tokens": 80,
                                "output_tokens": 20,
                                "input_token_details": {"cache_read": 10},
                            }
                        )
                    ]
                ]
            ),
            run_id=run_id,
        )

        data = tracker.to_dict()
        self.assertEqual(data["prompt_tokens"], 80)
        self.assertEqual(data["completion_tokens"], 20)
        self.assertEqual(data["cached_tokens"], 10)
        self.assertEqual(
            data["by_node"]["unknown"],
            {"prompt_tokens": 80, "completion_tokens": 20},
        )

    def test_missing_usage_is_ignored(self):
        tracker = UsageTracker()
        run_id = uuid4()
        tracker.on_llm_start({}, [], run_id=run_id)
        tracker.on_llm_end(_Result([[]], {}), run_id=run_id)

        data = tracker.to_dict()
        self.assertEqual(data["llm_calls"], 0)
        self.assertEqual(data["by_node"], {})
        self.assertNotIn("model", data)

    def test_attach_adds_usage_to_response(self):
        tracker = UsageTracker()
        tracker.record(100, 25, 10, "deepseek-flash", node="weather")
        payload = {"success": True}

        tracker.attach(payload)

        self.assertEqual(payload["usage"]["prompt_tokens"], 100)
        self.assertEqual(payload["usage"]["total_tokens"], 125)
        self.assertEqual(payload["usage"]["cached_tokens"], 10)
        self.assertEqual(payload["usage"]["llm_calls"], 1)
        self.assertEqual(
            payload["usage"]["by_node"],
            {"weather": {"prompt_tokens": 100, "completion_tokens": 25}},
        )


if __name__ == "__main__":
    unittest.main()
