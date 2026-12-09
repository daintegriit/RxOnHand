"""The public lookup's rate limiter.

Two of these cover bugs the previous implementation had and nothing caught:
unbounded memory growth, and charging every caller behind a load balancer to
one bucket.
"""

from dataclasses import dataclass

import pytest

from app.services.ratelimit import InMemoryRateLimiter, client_identity


# --- counting -------------------------------------------------------------


def test_requests_are_allowed_up_to_the_limit_then_refused():
    limiter = InMemoryRateLimiter()
    assert all(limiter.hit("1.2.3.4", limit=5) for _ in range(5))
    assert not limiter.hit("1.2.3.4", limit=5)


def test_callers_have_separate_budgets():
    limiter = InMemoryRateLimiter()
    for _ in range(5):
        limiter.hit("1.2.3.4", limit=5)
    assert limiter.hit("5.6.7.8", limit=5)


def test_the_window_rolls_forward():
    limiter = InMemoryRateLimiter()
    for _ in range(3):
        limiter.hit("1.2.3.4", limit=3)
    assert not limiter.hit("1.2.3.4", limit=3)

    # Age every recorded hit past the window rather than sleeping for it.
    limiter._hits["1.2.3.4"] = type(limiter._hits["1.2.3.4"])(
        t - 120 for t in limiter._hits["1.2.3.4"]
    )
    assert limiter.hit("1.2.3.4", limit=3)


def test_memory_is_bounded_under_a_flood_of_distinct_callers():
    """The previous limiter never evicted: every IP that ever called stayed
    in memory forever, which is a leak and a cheap way to grow the process."""
    limiter = InMemoryRateLimiter(max_tracked_keys=50)
    for i in range(5000):
        limiter.hit(f"10.0.{i // 256}.{i % 256}", limit=10)
    assert len(limiter._hits) <= 50


def test_eviction_still_bounds_memory_when_every_caller_is_active():
    """Eviction prefers stale keys; when there are none it must still shed
    load rather than grow without limit."""
    limiter = InMemoryRateLimiter(max_tracked_keys=20)
    for i in range(200):
        limiter.hit(f"10.0.0.{i}", limit=100)   # all recent, none stale
    assert len(limiter._hits) <= 20


# --- caller identity ------------------------------------------------------


@dataclass
class FakeClient:
    host: str


class FakeRequest:
    def __init__(self, socket_ip: str, forwarded: str | None = None):
        self.client = FakeClient(socket_ip)
        self.headers = {"x-forwarded-for": forwarded} if forwarded else {}


def test_without_trusted_proxies_the_socket_address_wins():
    """An X-Forwarded-For from a direct caller is a string they chose. Trusting
    it would let anyone rotate their identity and ignore the limit."""
    request = FakeRequest("203.0.113.9", forwarded="1.1.1.1")
    assert client_identity(request, trusted_proxy_hops=0) == "203.0.113.9"


def test_behind_one_proxy_the_real_caller_is_used():
    """Behind a load balancer every request shares one socket address. Charging
    them all to one bucket would rate-limit the entire internet as one caller."""
    request = FakeRequest("10.0.0.5", forwarded="198.51.100.7")
    assert client_identity(request, trusted_proxy_hops=1) == "198.51.100.7"


def test_a_forged_prefix_cannot_shift_the_identity():
    """The caller controls the left of the chain; only the rightmost entries
    were appended by infrastructure we run."""
    request = FakeRequest("10.0.0.5", forwarded="spoofed, 198.51.100.7")
    assert client_identity(request, trusted_proxy_hops=1) == "198.51.100.7"


def test_a_short_chain_falls_back_to_the_socket_address():
    """Fewer hops than configured means the header isn't what we expected;
    fall back rather than trust a value the caller may have written."""
    request = FakeRequest("10.0.0.5", forwarded="198.51.100.7")
    assert client_identity(request, trusted_proxy_hops=2) == "10.0.0.5"


def test_a_missing_client_does_not_crash():
    request = FakeRequest("1.2.3.4")
    request.client = None
    assert client_identity(request) == "unknown"
