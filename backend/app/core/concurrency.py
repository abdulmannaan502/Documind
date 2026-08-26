"""In-process concurrency limiting for expensive pipeline stages.

Deliberately simple — a per-process semaphore, not distributed/Redis-
based (see settings.MAX_CONCURRENT_*_REQUESTS docstrings for why that's
enough for this project's current deployment shape). Acquisition is
non-blocking: a request that can't get a slot immediately fails fast
with TooManyConcurrentRequestsError rather than queueing indefinitely,
which is what actually protects latency under a burst of concurrent
requests.
"""
import threading
import time
from contextlib import contextmanager
from functools import lru_cache

from app.core.config import get_settings


class TooManyRequestsError(Exception):
    def __init__(self, resource: str, limit: int, window_seconds: int) -> None:
        super().__init__(f"Too many {resource} attempts (limit={limit} per {window_seconds}s)")
        self.resource = resource
        self.limit = limit
        self.window_seconds = window_seconds


class FixedWindowRateLimiter:
    """A simple per-process, per-key fixed-window rate limiter.

    Deliberately not sliding/token-bucket and not Redis-backed — brute-
    force protection on /auth/register and /auth/login just needs "no
    more than N attempts per key per window", and a single backend
    process is the current deployment unit (same reasoning as Phase 7's
    ConcurrencyLimiter). Keyed by caller (e.g. client IP) so one abusive
    client can't lock out everyone else.
    """

    def __init__(self, resource: str, max_attempts: int, window_seconds: int) -> None:
        self.resource = resource
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._windows: dict[str, tuple[float, int]] = {}

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            window_start, count = self._windows.get(key, (now, 0))
            if now - window_start >= self.window_seconds:
                window_start, count = now, 0
            count += 1
            self._windows[key] = (window_start, count)
            if count > self.max_attempts:
                raise TooManyRequestsError(self.resource, self.max_attempts, self.window_seconds)


class TooManyConcurrentRequestsError(Exception):
    def __init__(self, resource: str, limit: int) -> None:
        super().__init__(f"Too many concurrent {resource} requests in progress (limit={limit})")
        self.resource = resource
        self.limit = limit


class ConcurrencyLimiter:
    def __init__(self, resource: str, max_concurrent: int) -> None:
        self.resource = resource
        self.max_concurrent = max_concurrent
        self._semaphore = threading.Semaphore(max_concurrent)

    @contextmanager
    def acquire(self):
        if not self._semaphore.acquire(blocking=False):
            raise TooManyConcurrentRequestsError(self.resource, self.max_concurrent)
        try:
            yield
        finally:
            self._semaphore.release()


@lru_cache
def get_embedding_limiter() -> ConcurrencyLimiter:
    return ConcurrencyLimiter("embedding", get_settings().MAX_CONCURRENT_EMBEDDING_REQUESTS)


@lru_cache
def get_rerank_limiter() -> ConcurrencyLimiter:
    return ConcurrencyLimiter("reranking", get_settings().MAX_CONCURRENT_RERANK_REQUESTS)


@lru_cache
def get_generation_limiter() -> ConcurrencyLimiter:
    return ConcurrencyLimiter("generation", get_settings().MAX_CONCURRENT_GENERATION_REQUESTS)


@lru_cache
def get_auth_rate_limiter() -> FixedWindowRateLimiter:
    settings = get_settings()
    return FixedWindowRateLimiter(
        "auth", settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS, settings.AUTH_RATE_LIMIT_WINDOW_SECONDS
    )
