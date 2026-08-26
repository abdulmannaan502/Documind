"""Unit tests for the readiness endpoint.

Exercises database/vector-store reachable/unreachable outcomes by
overriding get_db and get_vector_store, so these tests do not require a
running PostgreSQL or Qdrant server. See
tests/integration/test_readiness_integration.py for a test against a
real database.

Phase 7 note: /ready's response shape was deliberately extended (see
app/api/v1/health.py) to also report vector store, embedding, and
generation subsystem status — it now returns more than the original
{"status", "database"} pair. This is an intentional, documented contract
change (Phase 7H explicitly asks for it), not a regression.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.db.database import get_db
from app.main import app
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.factory import get_vector_store


@pytest.fixture
def client():
    return TestClient(app)


def _override_get_db_healthy():
    """Yield a session backed by an in-memory SQLite DB, which happily runs SELECT 1."""
    engine = create_engine("sqlite:///:memory:")
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()


class _BrokenSession:
    def execute(self, *args, **kwargs):
        raise SQLAlchemyError("could not connect to server")

    def close(self):
        pass


def _override_get_db_unavailable():
    yield _BrokenSession()


class _HealthyVectorStore:
    def count(self):
        return 0


class _BrokenVectorStore:
    def count(self):
        raise VectorStoreUnavailableError("could not connect to Qdrant")


@pytest.fixture(autouse=True)
def _cleanup_overrides():
    yield
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_vector_store, None)


def test_ready_returns_200_when_all_infra_reachable(client):
    app.dependency_overrides[get_db] = _override_get_db_healthy
    app.dependency_overrides[get_vector_store] = lambda: _HealthyVectorStore()

    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["database"] == "connected"
    assert body["vector_store"] == "connected"
    # Informational subsystem fields — never gate readiness.
    assert "configured_model" in body["embedding"]
    assert "enabled" in body["generation"]
    assert "configured" in body["generation"]


def test_ready_returns_503_when_database_unavailable(client):
    app.dependency_overrides[get_db] = _override_get_db_unavailable
    app.dependency_overrides[get_vector_store] = lambda: _HealthyVectorStore()

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "NOT_READY"
    assert body["error"]["details"]["database"] == "unavailable"
    assert body["error"]["details"]["vector_store"] == "connected"


def test_ready_returns_503_when_vector_store_unavailable(client):
    app.dependency_overrides[get_db] = _override_get_db_healthy
    app.dependency_overrides[get_vector_store] = lambda: _BrokenVectorStore()

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "NOT_READY"
    assert body["error"]["details"]["vector_store"] == "unavailable"
    assert body["error"]["details"]["database"] == "connected"


def test_ready_returns_503_when_both_unavailable(client):
    app.dependency_overrides[get_db] = _override_get_db_unavailable
    app.dependency_overrides[get_vector_store] = lambda: _BrokenVectorStore()

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["details"]["database"] == "unavailable"
    assert body["error"]["details"]["vector_store"] == "unavailable"


def test_ready_never_loads_the_embedding_model(client):
    """Readiness must stay fast — it must not trigger the (potentially
    multi-second) embedding/reranker model load. We can't directly assert
    "no model was loaded" without real infra, but we can assert the
    endpoint responds quickly and reports the *configured* model name
    only, never an actual loaded-model identity check."""
    import time

    app.dependency_overrides[get_db] = _override_get_db_healthy
    app.dependency_overrides[get_vector_store] = lambda: _HealthyVectorStore()

    start = time.perf_counter()
    response = client.get("/api/v1/ready")
    duration = time.perf_counter() - start

    assert response.status_code == 200
    assert duration < 2.0  # generous ceiling — a real model load takes seconds
    assert response.json()["embedding"]["configured_model"]


def test_ready_reports_generation_configured_even_without_calling_openai(client):
    app.dependency_overrides[get_db] = _override_get_db_healthy
    app.dependency_overrides[get_vector_store] = lambda: _HealthyVectorStore()

    response = client.get("/api/v1/ready")

    # Must not attempt any OpenAI call — configuration is reported from
    # settings only. Presence of the field (regardless of value in this
    # test environment) is what's being asserted.
    assert isinstance(response.json()["generation"]["configured"], bool)
