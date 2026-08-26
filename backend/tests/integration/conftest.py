"""Shared fixtures for integration tests (real PostgreSQL required).

`pg_user` creates a real User row and overrides get_current_active_user
app-wide so integration tests that drive the API via TestClient(app)
don't each need to duplicate the same auth-setup boilerplate. Tests that
need a *second*, distinct user (for cross-user authorization tests) call
`make_pg_user` directly instead.
"""
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user
from app.core.security import hash_password
from app.db.database import engine
from app.main import app
from app.models.user import User


@pytest.fixture
def make_pg_user():
    """Factory: create and commit a real User row in PostgreSQL. Returns
    the User; caller is responsible for nothing — cleanup runs at the end
    of the test via the returned id being deleted here on fixture teardown
    is not automatic per-call, so tests needing multiple users should track
    ids themselves if they want to delete promptly (users otherwise persist
    for the life of the test database, harmless for a throwaway test DB)."""
    created_ids: list[uuid.UUID] = []

    def _make(email: str | None = None) -> User:
        with Session(engine) as session:
            user = User(
                email=email or f"{uuid.uuid4().hex}@example.com",
                hashed_password=hash_password("irrelevant-password"),
                is_active=True,
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            created_ids.append(user.id)
            # Detach so the returned object's attributes stay usable after
            # this session closes.
            session.expunge(user)
            return user

    yield _make

    if created_ids:
        with engine.connect() as conn:
            for user_id in created_ids:
                conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
            conn.commit()


@pytest.fixture
def pg_user(make_pg_user) -> User:
    return make_pg_user()


@pytest.fixture
def authed_as(pg_user):
    """Overrides get_current_active_user app-wide to return `pg_user` for
    the duration of the test. Call `authed_as(other_user)` to switch which
    user subsequent requests are authenticated as (e.g. for cross-user
    authorization tests)."""

    def _set(user: User = pg_user):
        app.dependency_overrides[get_current_active_user] = lambda: user
        return user

    _set(pg_user)
    yield _set
    app.dependency_overrides.pop(get_current_active_user, None)
