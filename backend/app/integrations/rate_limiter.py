"""Per-API-key async sliding-window rate limiter (<= 30 req/min)."""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections import deque
from collections.abc import Awaitable, Callable

HARD_MAX_REQUESTS_PER_MINUTE = 30


def hash_api_key(api_key: str) -> str:
    """Return SHA-256 hex digest so raw API keys are never kept in limiter state."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


class AsyncKeyedRateLimiter:
    """Enforces at most `max_requests` per `window_seconds` per hashed API key."""

    def __init__(
        self,
        max_requests: int = 25,
        window_seconds: float = 60.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        if max_requests > HARD_MAX_REQUESTS_PER_MINUTE and window_seconds >= 60.0:
            raise ValueError(
                f"TMS rate limit cannot exceed {HARD_MAX_REQUESTS_PER_MINUTE} requests per minute."
            )
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._sleep = sleep_fn
        self._locks: dict[str, asyncio.Lock] = {}
        self._buckets: dict[str, deque[float]] = {}

    async def acquire(self, api_key_hash: str) -> float:
        """Wait until a slot is available and return total seconds waited."""
        lock = self._locks.setdefault(api_key_hash, asyncio.Lock())
        waited = 0.0
        async with lock:
            bucket = self._buckets.setdefault(api_key_hash, deque())
            while True:
                now = self._clock()
                cutoff = now - self.window_seconds
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if len(bucket) < self.max_requests:
                    bucket.append(now)
                    return waited
                wait_for = max(0.0, (bucket[0] + self.window_seconds) - now)
                await self._sleep(wait_for)
                waited += wait_for
