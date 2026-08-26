"""Integration test: readiness endpoint against real PostgreSQL + Qdrant.

Skipped unless both are actually reachable (e.g.
`docker compose up postgres qdrant` locally). Run explicitly with:

    pytest -m integration
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.database import engine
from app.main import app
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.qdrant import QdrantVectorStore

pytestmark = pytest.mark.integration


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _qdrant_reachable() -> bool:
    try:
        QdrantVectorStore(get_settings().QDRANT_URL, "documind_connectivity_check").count()
        return True
    except VectorStoreUnavailableError:
        return False


@pytest.mark.skipif(not _database_reachable(), reason="PostgreSQL is not reachable at DATABASE_URL")
@pytest.mark.skipif(not _qdrant_reachable(), reason="Qdrant is not reachable at QDRANT_URL")
def test_ready_against_real_infrastructure():
    client = TestClient(app)
    response = client.get(f"{get_settings().API_V1_PREFIX}/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["database"] == "connected"
    assert body["vector_store"] == "connected"
    assert body["embedding"]["configured_model"] == get_settings().EMBEDDING_MODEL
    assert body["generation"]["enabled"] == get_settings().GENERATION_ENABLED
