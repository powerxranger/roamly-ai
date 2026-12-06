"""In-process sliding-window rate limiting for the public demo.

The limiter is deliberately small and dependency-free. It protects the paid
LLM budget from casual abuse while keeping the demo frictionless. State lives
in this process only; a multi-instance deployment should move the counters to
Redis (the interface is intentionally narrow).
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass

from starlette.requests import Request


@dataclass(frozen=True)
class RateLimit:
    """A maximum number of hits allowed inside a rolling window."""

    max_requests: int
    window_seconds: int


class RateLimitExceeded(Exception):
    """Raised when a caller has spent its planning budget."""

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class SlidingWindowLimiter:
    """Tracks hits per key and answers allow/deny for multiple windows."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def hit(
        self,
        key: str,
        limit: RateLimit,
        now: float | None = None,
    ) -> tuple[bool, int, int]:
        """Record a hit and return ``(allowed, retry_after, remaining)``.

        ``now`` is injectable so tests do not have to sleep.
        """
        if limit.max_requests <= 0:
            return True, 0, 0

        current = time.monotonic() if now is None else now
        cutoff = current - limit.window_seconds

        async with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= limit.max_requests:
                retry_after = max(
                    1,
                    int(limit.window_seconds - (current - hits[0])) + 1,
                )
                return False, retry_after, 0

            hits.append(current)
            return True, 0, limit.max_requests - len(hits)

    async def reset(self) -> None:
        """Clear all counters (used by tests)."""
        async with self._lock:
            self._hits.clear()


def client_ip(request: Request) -> str:
    """Best-effort client address, including proxy-forwarded requests.

    Render and Vercel sit in front of the app, so the socket peer is usually a
    proxy. The leftmost forwarded address is the original client. Locally the
    header is absent and the socket peer is used directly.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first

    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()

    return request.client.host if request.client else "unknown"
