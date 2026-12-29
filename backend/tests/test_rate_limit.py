"""Tests for the public-demo rate limiter."""

import unittest
from unittest.mock import AsyncMock, patch

from starlette.requests import Request

from src.config.settings import RATE_LIMIT_PLAN_GUEST_BURST
from src.utils.rate_limit import (
    RateLimit,
    RateLimitExceeded,
    SlidingWindowLimiter,
    client_ip,
    charge_plan_quota,
    planning_limiter,
)


def make_request(headers=None, client=("1.2.3.4", 1234)) -> Request:
    raw_headers = [
        (key.lower().encode(), value.encode())
        for key, value in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": raw_headers,
            "client": client,
        }
    )


class SlidingWindowLimiterTests(unittest.IsolatedAsyncioTestCase):
    async def test_allows_requests_up_to_the_limit(self):
        limiter = SlidingWindowLimiter()
        limit = RateLimit(3, 60)

        for index in range(3):
            allowed, retry_after, remaining = await limiter.hit(
                "guest", limit, now=100.0 + index
            )
            self.assertTrue(allowed)
            self.assertEqual(retry_after, 0)
            self.assertEqual(remaining, 2 - index)

    async def test_blocks_the_request_after_the_limit(self):
        limiter = SlidingWindowLimiter()
        limit = RateLimit(3, 60)
        for index in range(3):
            await limiter.hit("guest", limit, now=100.0 + index)

        allowed, retry_after, remaining = await limiter.hit(
            "guest", limit, now=104.0
        )

        self.assertFalse(allowed)
        self.assertGreaterEqual(retry_after, 1)
        self.assertEqual(remaining, 0)

    async def test_window_rolls_over(self):
        limiter = SlidingWindowLimiter()
        limit = RateLimit(2, 60)
        await limiter.hit("guest", limit, now=100.0)
        await limiter.hit("guest", limit, now=110.0)

        allowed, retry_after, _ = await limiter.hit("guest", limit, now=161.0)

        self.assertTrue(allowed)
        self.assertEqual(retry_after, 0)

    async def test_keys_are_independent(self):
        limiter = SlidingWindowLimiter()
        limit = RateLimit(1, 60)
        await limiter.hit("guest-a", limit, now=100.0)

        allowed, _, _ = await limiter.hit("guest-b", limit, now=100.0)

        self.assertTrue(allowed)

    async def test_zero_limit_means_unlimited(self):
        limiter = SlidingWindowLimiter()
        limit = RateLimit(0, 60)

        for _ in range(10):
            allowed, retry_after, remaining = await limiter.hit(
                "guest", limit, now=100.0
            )
            self.assertTrue(allowed)
            self.assertEqual(retry_after, 0)
            self.assertEqual(remaining, 0)


class ClientIpTests(unittest.TestCase):
    def test_ignores_forwarded_headers_from_untrusted_peer(self):
        request = make_request(
            {"x-forwarded-for": "203.0.113.9, 10.0.0.1"},
            client=("198.51.100.20", 1234),
        )
        self.assertEqual(client_ip(request), "198.51.100.20")

    def test_reads_rightmost_untrusted_from_trusted_proxy_chain(self):
        # Leftmost value is client-supplied; the trusted proxy appends 203.0.113.9.
        request = make_request(
            {"x-forwarded-for": "1.1.1.1, 203.0.113.9, 10.0.0.1"},
            client=("10.0.0.1", 1234),
        )
        self.assertEqual(client_ip(request), "203.0.113.9")

    def test_uses_x_real_ip_from_trusted_proxy(self):
        request = make_request(
            {"x-real-ip": "198.51.100.7"}, client=("127.0.0.1", 1234)
        )
        self.assertEqual(client_ip(request), "198.51.100.7")

    def test_falls_back_to_the_socket_peer(self):
        request = make_request()
        self.assertEqual(client_ip(request), "1.2.3.4")

    def test_rate_limit_exception_carries_retry_after(self):
        error = RateLimitExceeded("Try later", 42)
        self.assertEqual(error.message, "Try later")
        self.assertEqual(error.retry_after, 42)


class PlanningQuotaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await planning_limiter.reset()

    async def asyncTearDown(self):
        await planning_limiter.reset()

    async def test_blocks_after_the_guest_burst(self):
        for _ in range(RATE_LIMIT_PLAN_GUEST_BURST):
            await charge_plan_quota("user-1")

        with self.assertRaises(RateLimitExceeded):
            await charge_plan_quota("user-1")

    async def test_guests_have_independent_budgets(self):
        for _ in range(RATE_LIMIT_PLAN_GUEST_BURST):
            await charge_plan_quota("user-1")

        await charge_plan_quota("user-2")

    async def test_global_daily_budget_is_the_final_backstop(self):
        with patch("src.utils.rate_limit.RATE_LIMIT_PLAN_GLOBAL_DAILY", 2):
            await charge_plan_quota("user-1")
            await charge_plan_quota("user-2")

            with self.assertRaises(RateLimitExceeded) as caught:
                await charge_plan_quota("user-3")

        self.assertIn("daily planning budget", caught.exception.message)

    async def test_chat_intents_do_not_charge_the_planning_quota(self):
        from src.graph.workflow import enforce_planning_quota

        with patch(
            "src.graph.workflow.charge_plan_quota", new=AsyncMock()
        ) as enforce:
            await enforce_planning_quota(
                {"intent": {"intent_type": "question"}, "user_id": "u"}
            )
            enforce.assert_not_awaited()

            await enforce_planning_quota(
                {"intent": {"intent_type": "new_trip"}, "user_id": "u"}
            )
            enforce.assert_awaited_once_with("u")


if __name__ == "__main__":
    unittest.main()
