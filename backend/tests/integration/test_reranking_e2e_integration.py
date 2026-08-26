"""End-to-end reranking integration test.

Real PostgreSQL + real Qdrant + the real, configured embedding model +
the real, configured reranker model:

    upload -> ingest -> index -> POST /api/v1/search -> dense + lexical
    -> RRF -> cross-encoder -> final results

Skipped unless both PostgreSQL and Qdrant are reachable; also downloads/
loads both real models (marked `model`).
"""
import io
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.base_models import Base
from app.db.database import engine
from app.main import app
from app.services.storage.factory import get_storage
from app.services.storage.local import LocalDocumentStorage
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.factory import get_vector_store
from app.services.vectorstore.qdrant import QdrantVectorStore
from tests.conftest import FIXTURES_DIR


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _qdrant_reachable() -> bool:
    from app.core.config import get_settings

    try:
        QdrantVectorStore(get_settings().QDRANT_URL, "documind_connectivity_check").count()
        return True
    except VectorStoreUnavailableError:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.model,
    pytest.mark.skipif(not _database_reachable(), reason="PostgreSQL is not reachable at DATABASE_URL"),
    pytest.mark.skipif(not _qdrant_reachable(), reason="Qdrant is not reachable at QDRANT_URL"),
]


@pytest.fixture
def reranked_client(tmp_path, authed_as):
    Base.metadata.create_all(bind=engine)

    from app.core.config import get_settings

    collection_name = f"documind_test_{uuid.uuid4().hex[:8]}"
    test_store = QdrantVectorStore(get_settings().QDRANT_URL, collection_name)
    storage = LocalDocumentStorage(tmp_path / "documents")

    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_vector_store] = lambda: test_store
    client = TestClient(app)

    yield client

    app.dependency_overrides.pop(get_storage, None)
    app.dependency_overrides.pop(get_vector_store, None)
    test_store.delete_collection()


def test_full_pipeline_with_reranking(reranked_client):
    """Requires RERANKER_ENABLED=true (the default) in the environment
    this test runs under."""
    from app.core.config import get_settings

    if not get_settings().RERANKER_ENABLED:
        pytest.skip("RERANKER_ENABLED=false in this environment")

    document_id = None
    try:
        content = (FIXTURES_DIR / "test.md").read_bytes()
        upload_response = reranked_client.post(
            "/api/v1/documents",
            files={"file": ("reranking-e2e-test.md", io.BytesIO(content), "text/markdown")},
        )
        assert upload_response.status_code == 201
        document_id = upload_response.json()["id"]
        assert upload_response.json()["chunk_count"] > 0

        index_response = reranked_client.post(f"/api/v1/documents/{document_id}/index")
        assert index_response.status_code == 200
        assert index_response.json()["failed_chunks"] == 0

        search_response = reranked_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 5})
        assert search_response.status_code == 200
        body = search_response.json()

        assert body["retrieval"]["strategy"] == "hybrid_rrf_reranked"
        assert body["retrieval"]["reranking_enabled"] is True
        assert body["retrieval"]["reranking_available"] is True

        matched = [r for r in body["results"] if r["document_id"] == document_id]
        assert matched, "expected document did not appear in reranked results"
        assert all(r["rerank_score"] is not None for r in matched)
        assert all(r["rrf_score"] is not None for r in matched)

        leave_hits = [r for r in matched if r["section"] == "Leave Policy"]
        assert leave_hits, "expected chunk with section='Leave Policy' did not appear"
        assert leave_hits[0]["page_number"] == 1

        # Final order must match descending rerank_score, chunk_id tiebreak.
        scores = [r["rerank_score"] for r in body["results"]]
        assert scores == sorted(scores, reverse=True)

        # top_k respected.
        assert len(body["results"]) <= 5

        # Repeated query -> deterministic ordering.
        second_response = reranked_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 5})
        first_order = [r["chunk_id"] for r in body["results"]]
        second_order = [r["chunk_id"] for r in second_response.json()["results"]]
        assert first_order == second_order

        # Re-indexing must not duplicate results.
        reindex_response = reranked_client.post(f"/api/v1/documents/{document_id}/index")
        assert reindex_response.status_code == 200

        third_response = reranked_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 5})
        third_matched = [r for r in third_response.json()["results"] if r["document_id"] == document_id]
        third_ids = [r["chunk_id"] for r in third_matched]
        assert len(third_ids) == len(set(third_ids))

        delete_response = reranked_client.delete(f"/api/v1/documents/{document_id}")
        assert delete_response.status_code == 204
        document_id = None
    finally:
        if document_id is not None:
            with engine.connect() as conn:
                conn.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document_id})
                conn.commit()
