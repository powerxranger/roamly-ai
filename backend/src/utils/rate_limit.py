"""In-process sliding-window rate limiting for the public demo.

The limiter is deliberately small and dependency-free. It protects the paid
LLM budget from casual abuse while keeping the demo frictionless. State lives
in this process only; a multi-instance deployment should move the counters to
Redis (the interface is intentionally narrow).
"""

from __future__ import annotations

import asyncio
import ipaddress
import time
from collections import deque
from dataclasses import dataclass

from starlette.requests import Request

from src.config.settings import (
    RATE_LIMIT_ENABLED,
    RATE_LIMIT_PLAN_GLOBAL_DAILY,
    RATE_LIMIT_PLAN_GLOBAL_DAILY_WINDOW,
    RATE_LIMIT_PLAN_GUEST_BURST,
    RATE_LIMIT_PLAN_GUEST_BURST_WINDOW,
    RATE_LIMIT_PLAN_GUEST_DAILY,
    RATE_LIMIT_PLAN_GUEST_DAILY_WINDOW,
    TRUSTED_PROXY_IPS,
)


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
        self._last_seen: dict[str, float] = {}
        self._lock = asyncio.Lock()

    def _prune(self, key: str, limit: RateLimit, current: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        cutoff = current - limit.window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()
        return hits

    def _evict_idle(self, current: float) -> None:
        if len(self._hits) <= 2048:
            return
        stale = [
            key
            for key, seen in self._last_seen.items()
            if current - seen > 172800
        ]
        for key in stale:
            self._hits.pop(key, None)
            self._last_seen.pop(key, None)
        max_keys = 4096
        if len(self._hits) > max_keys:
            ordered = sorted(
                self._last_seen.items(), key=lambda item: item[1]
            )
            for key, _seen in ordered[: len(self._hits) - max_keys]:
                self._hits.pop(key, None)
                self._last_seen.pop(key, None)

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

        async with self._lock:
            hits = self._prune(key, limit, current)
            self._last_seen[key] = current

            if len(hits) >= limit.max_requests:
                retry_after = max(
                    1,
                    int(limit.window_seconds - (current - hits[0])) + 1,
                )
                return False, retry_after, 0

            hits.append(current)
            self._evict_idle(current)
            return True, 0, limit.max_requests - len(hits)

    async def hit_all(
        self,
        windows: list[tuple[str, RateLimit]],
        now: float | None = None,
    ) -> tuple[str | None, int]:
        """Atomically record one hit in every window, or reject all of them.

        Returns ``(blocking_key, retry_after)``. ``blocking_key`` is None when
        every window allowed the request. Rejected calls never consume quota
        from the other windows.
        """
        if not windows:
            return None, 0

        current = time.monotonic() if now is None else now

        async with self._lock:
            for key, limit in windows:
                if limit.max_requests <= 0:
                    continue
                hits = self._prune(key, limit, current)
                self._last_seen[key] = current
                if len(hits) >= limit.max_requests:
                    retry_after = max(
                        1,
                        int(limit.window_seconds - (current - hits[0])) + 1,
                    )
                    return key, retry_after

            for key, limit in windows:
                if limit.max_requests <= 0:
                    continue
                self._hits.setdefault(key, deque()).append(current)
                self._last_seen[key] = current
            self._evict_idle(current)
            return None, 0

    async def reset(self) -> None:
        """Clear all counters (used by tests)."""
        async with self._lock:
            self._hits.clear()
            self._last_seen.clear()


def _valid_ip(host: str) -> str | None:
    try:
        return str(ipaddress.ip_address(str(host).split("%", 1)[0]))
    except ValueError:
        return None


def _is_trusted_proxy(host: str) -> bool:
    """True when a socket peer belongs to a configured trusted proxy network."""
    normalized = _valid_ip(host)
    if normalized is None:
        return False
    address = ipaddress.ip_address(normalized)
    for token in str(TRUSTED_PROXY_IPS or "").split(","):
        candidate = token.strip()
        if not candidate:
            continue
        try:
            network = ipaddress.ip_network(candidate, strict=False)
        except ValueError:
            continue
        if address in network:
            return True
    return False


def client_ip(request: Request) -> str:
    """Best-effort client address, trusting proxy headers only from proxies.

    Forwarded headers are client-controlled unless the immediate socket peer is
    a configured trusted proxy. Behind a trusted proxy chain, read from the
    right so a spoofed leftmost value cannot override the address appended by
    the proxy. Values that are not valid IP addresses are ignored.
    """
    client = getattr(request, "client", None)
    peer = getattr(client, "host", None) or "unknown"
    if not _is_trusted_proxy(peer):
        return peer

    headers = getattr(request, "headers", None)
    forwarded = headers.get("x-forwarded-for") if headers is not None else None
    if forwarded:
        chain = [
            valid
            for part in forwarded.split(",")
            if (valid := _valid_ip(part.strip())) is not None
        ]
        for candidate in reversed(chain):
            if not _is_trusted_proxy(candidate):
                return candidate
        if chain:
            return chain[0]

    real_ip = headers.get("x-real-ip") if headers is not None else None
    if real_ip:
        valid = _valid_ip(real_ip.strip())
        if valid:
            return valid

    return peer


def limit_message(retry_after: int, kind: str = "planning") -> str:
    """Human-readable wait message for a blocked request."""
    minutes = max(1, round(retry_after / 60))
    unit = "minute" if minutes == 1 else "minutes"

    if kind == "profile":
        return (
            "Too many new demo profiles from this network. "
            f"Please try again in about {minutes} {unit}."
        )
    if kind == "message":
        return (
            "You're sending messages faster than the demo allows. "
            f"Please try again in about {minutes} {unit}."
        )
    if kind == "global":
        return (
            "The demo has reached its daily planning budget. "
            "Please try again later."
        )
    return (
        "You've reached the demo's planning limit for now. "
        f"Please try again in about {minutes} {unit}."
    )


# Planning quota is checked after the router classifies the request, so only
# the expensive research/synthesis path consumes it.
planning_limiter = SlidingWindowLimiter()


async def charge_plan_quota(user_id: str) -> None:
    """Raise when a guest has spent its planning budget for the window."""
    if not RATE_LIMIT_ENABLED or not user_id:
        return

    windows = [
        (
            f"plan-plan-burst:{user_id}",
            RateLimit(RATE_LIMIT_PLAN_GUEST_BURST, RATE_LIMIT_PLAN_GUEST_BURST_WINDOW),
        ),
        (
            f"plan-plan-daily:{user_id}",
            RateLimit(RATE_LIMIT_PLAN_GUEST_DAILY, RATE_LIMIT_PLAN_GUEST_DAILY_WINDOW),
        ),
        (
            "plan-global-daily",
            RateLimit(
                RATE_LIMIT_PLAN_GLOBAL_DAILY,
                RATE_LIMIT_PLAN_GLOBAL_DAILY_WINDOW,
            ),
        ),
    ]

    blocking_key, retry_after = await planning_limiter.hit_all(windows)
    if blocking_key is not None:
        kind = "global" if blocking_key == "plan-global-daily" else "planning"
        raise RateLimitExceeded(limit_message(retry_after, kind), retry_after)
