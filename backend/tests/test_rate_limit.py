"""Tests for the public-demo rate limiter."""

import unittest

from starlette.requests import Request

from src.utils.rate_limit import (
    RateLimit,
    RateLimitExceeded,
    SlidingWindowLimiter,
    client_ip,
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
    def test_prefers_the_first_forwarded_address(self):
        request = make_request({"x-forwarded-for": "203.0.113.9, 10.0.0.1"})
        self.assertEqual(client_ip(request), "203.0.113.9")

    def test_uses_x_real_ip_without_forwarded_header(self):
        request = make_request({"x-real-ip": "198.51.100.7"})
        self.assertEqual(client_ip(request), "198.51.100.7")

    def test_falls_back_to_the_socket_peer(self):
        request = make_request()
        self.assertEqual(client_ip(request), "1.2.3.4")

    def test_rate_limit_exception_carries_retry_after(self):
        error = RateLimitExceeded("Try later", 42)
        self.assertEqual(error.message, "Try later")
        self.assertEqual(error.retry_after, 42)


if __name__ == "__main__":
    unittest.main()
