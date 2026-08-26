"""Rate limiting on the unauthenticated auth endpoints (Phase 8 / 7G-style
resource protection). Uses a tiny limit via direct Settings/limiter
construction rather than the real default (10/60s) so the test is fast
and doesn't depend on AUTH_RATE_LIMIT_MAX_ATTEMPTS staying at its current
default value.
"""
from app.core.concurrency import FixedWindowRateLimiter, TooManyRequestsError, get_auth_rate_limiter
from app.main import app


def test_login_returns_429_after_exceeding_the_limit(auth_client):
    tiny_limiter = FixedWindowRateLimiter("auth", max_attempts=2, window_seconds=60)
    app.dependency_overrides[get_auth_rate_limiter] = lambda: tiny_limiter
    try:
        for _ in range(2):
            response = auth_client.post(
                "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever12"}
            )
            assert response.status_code == 401  # under the limit, ordinary auth failure

        third = auth_client.post(
            "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever12"}
        )
        assert third.status_code == 429
        assert third.json()["error"]["code"] == "TOO_MANY_AUTH_ATTEMPTS"
    finally:
        app.dependency_overrides.pop(get_auth_rate_limiter, None)


def test_rate_limiter_is_keyed_per_action_and_client():
    limiter = FixedWindowRateLimiter("auth", max_attempts=1, window_seconds=60)
    limiter.check("login:1.2.3.4")  # first attempt from this client, fine
    limiter.check("register:1.2.3.4")  # different action, separate quota
    import pytest

    with pytest.raises(TooManyRequestsError):
        limiter.check("login:1.2.3.4")  # second login attempt from same client
    limiter.check("login:5.6.7.8")  # different client, unaffected
