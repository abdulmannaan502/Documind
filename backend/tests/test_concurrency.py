"""Unit tests for the in-process concurrency limiter (Phase 7G)."""
import threading

import pytest

from app.core.concurrency import ConcurrencyLimiter, TooManyConcurrentRequestsError


def test_acquire_succeeds_under_the_limit():
    limiter = ConcurrencyLimiter("test", max_concurrent=2)
    with limiter.acquire():
        pass  # must not raise


def test_slot_is_released_after_the_with_block():
    limiter = ConcurrencyLimiter("test", max_concurrent=1)
    with limiter.acquire():
        pass
    with limiter.acquire():  # the slot must be free again
        pass


def test_exceeding_the_limit_raises_immediately_not_blocking():
    limiter = ConcurrencyLimiter("test", max_concurrent=1)
    with limiter.acquire():
        with pytest.raises(TooManyConcurrentRequestsError):
            with limiter.acquire():
                pass  # pragma: no cover — must never get here


def test_error_reports_resource_name_and_limit():
    limiter = ConcurrencyLimiter("embedding", max_concurrent=3)
    with limiter.acquire():
        with limiter.acquire():
            with limiter.acquire():
                try:
                    with limiter.acquire():
                        pass
                    assert False, "expected TooManyConcurrentRequestsError"
                except TooManyConcurrentRequestsError as exc:
                    assert exc.resource == "embedding"
                    assert exc.limit == 3


def test_slot_is_released_even_if_the_wrapped_code_raises():
    limiter = ConcurrencyLimiter("test", max_concurrent=1)
    with pytest.raises(RuntimeError):
        with limiter.acquire():
            raise RuntimeError("boom")
    with limiter.acquire():  # must still be available afterward
        pass


def test_concurrent_threads_respect_the_limit():
    limiter = ConcurrencyLimiter("test", max_concurrent=2)
    barrier_entered = threading.Event()
    rejected = []
    release = threading.Event()

    def _hold_slot():
        with limiter.acquire():
            barrier_entered.set()
            release.wait(timeout=2)

    def _hold_slot_2():
        with limiter.acquire():
            release.wait(timeout=2)

    t1 = threading.Thread(target=_hold_slot)
    t2 = threading.Thread(target=_hold_slot_2)
    t1.start()
    t2.start()
    barrier_entered.wait(timeout=2)

    # Both slots are now held — a third acquire attempt must fail.
    try:
        with limiter.acquire():
            pass
        rejected.append(False)
    except TooManyConcurrentRequestsError:
        rejected.append(True)
    finally:
        release.set()
        t1.join(timeout=2)
        t2.join(timeout=2)

    assert rejected == [True]
