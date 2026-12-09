"""Rate limiting for the public lookup.

The version this replaces was a module-level dict. Three things were wrong with
it, and only the first was written down:

1. Per-process. Two uvicorn workers meant two independent budgets, so the real
   limit was N times what the number said.
2. It never evicted. Every caller IP that ever hit the endpoint stayed in memory
   with its timestamps — a slow leak, and a cheap way to grow the process.
3. It read `request.client.host`, which behind a load balancer is the balancer.
   Every caller would have shared one budget, so a single busy client would
   rate-limit the entire internet.

The fix for (3) is the subtle one: X-Forwarded-For can be forged by the caller,
so only the entries appended by infrastructure you control are trustworthy.
`trusted_proxy_hops` says how many that is, counting from the right.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Protocol

from fastapi import Request


class RateLimiter(Protocol):
    def hit(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        """Record a request. False means the caller is over budget."""
        ...


class InMemoryRateLimiter:
    """Correct for exactly one worker. The default, so local development needs
    no Redis, and the wrong choice for anything serving real traffic."""

    def __init__(self, max_tracked_keys: int = 10_000) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._max_tracked_keys = max_tracked_keys

    def hit(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds

        window = self._hits.get(key)
        if window is None:
            if len(self._hits) >= self._max_tracked_keys:
                self._evict(cutoff)
            window = deque()
            self._hits[key] = window

        while window and window[0] < cutoff:
            window.popleft()

        if len(window) >= limit:
            return False
        window.append(now)
        return True

    def _evict(self, cutoff: float) -> None:
        """Drop keys whose whole window has expired. If that frees nothing —
        every tracked caller is currently active — drop the oldest half rather
        than grow without bound."""
        stale = [k for k, w in self._hits.items() if not w or w[-1] < cutoff]
        for key in stale:
            del self._hits[key]
        if stale:
            return
        by_age = sorted(self._hits.items(), key=lambda kv: kv[1][-1])
        for key, _ in by_age[: len(by_age) // 2]:
            del self._hits[key]


class RedisRateLimiter:
    """Shared across workers and hosts. A fixed window, not a sliding one: a
    caller can spend two budgets across a window boundary. That is the standard
    trade and it is fine here, where the limit exists to stop scraping rather
    than to meter anything billable."""

    def __init__(self, url: str) -> None:
        import redis  # imported here so redis is optional unless configured

        self._redis = redis.Redis.from_url(url, decode_responses=True)

    def hit(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        bucket = int(time.time() // window_seconds)
        redis_key = f"ratelimit:{key}:{bucket}"
        pipe = self._redis.pipeline()
        pipe.incr(redis_key)
        pipe.expire(redis_key, window_seconds + 1)
        count, _ = pipe.execute()
        return int(count) <= limit


def build_limiter(redis_url: str | None) -> RateLimiter:
    if redis_url:
        return RedisRateLimiter(redis_url)
    return InMemoryRateLimiter()


def client_identity(request: Request, trusted_proxy_hops: int = 0) -> str:
    """Who to charge this request to.

    With no trusted proxies, the socket address is the only honest answer; an
    X-Forwarded-For header from a direct caller is just a string they chose.
    With N trusted proxies, the client is the entry N from the right, because
    everything further right was appended by infrastructure we control and
    everything further left the caller could have written.
    """
    if trusted_proxy_hops > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        chain = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(chain) >= trusted_proxy_hops:
            return chain[-trusted_proxy_hops]

    return request.client.host if request.client else "unknown"
