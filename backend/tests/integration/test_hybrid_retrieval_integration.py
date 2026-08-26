"""End-to-end hybrid retrieval integration test (Phase 4 scope: dense +
lexical + RRF only — reranking explicitly disabled for this test, since
Phase 5 made it on by default; see
tests/integration/test_reranking_e2e_integration.py for the
dense+lexical+RRF+reranker pipeline).

Real PostgreSQL + real Qdrant + the real, configured embedding model
(BAAI/bge-small-en-v1.5 by default):

    upload -> ingest -> index -> POST /api/v1/search -> dense + lexical -> RRF -> results

Skipped unless both PostgreSQL and Qdrant are reachable.
"""
import io
import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user, get_retrieval_service
from app.core.security import hash_password
from app.db.base_models import Base
from app.db.database import engine, get_db
from app.embedding.base import EmbeddingProvider
from app.embedding.factory import get_embedding_provider
from app.main import app
from app.models.user import User
from app.retrieval.dense import DenseRetriever
from app.retrieval.fusion import RRFFusion
from app.retrieval.lexical import LexicalRetriever
from app.retrieval.service import RetrievalService
from app.services.storage.factory import get_storage
from app.services.storage.local import LocalDocumentStorage
from app.services.vectorstore.base import VectorStore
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
def hybrid_client(tmp_path):
    Base.metadata.create_all(bind=engine)

    from app.core.config import get_settings

    settings = get_settings()
    collection_name = f"documind_test_{uuid.uuid4().hex[:8]}"
    test_store = QdrantVectorStore(settings.QDRANT_URL, collection_name)
    storage = LocalDocumentStorage(tmp_path / "documents")

    with Session(engine) as setup_session:
        user = User(
            email=f"{uuid.uuid4().hex}@example.com",
            hashed_password=hash_password("irrelevant-password"),
            is_active=True,
        )
        setup_session.add(user)
        setup_session.commit()
        setup_session.refresh(user)
        user_id = user.id

    def _retrieval_service_without_reranking(
        db: Session = Depends(get_db),
        embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
        vector_store: VectorStore = Depends(get_vector_store),
    ) -> RetrievalService:
        dense = DenseRetriever(db, embedding_provider, vector_store, top_k=settings.DENSE_TOP_K, owner_id=user_id)
        lexical = LexicalRetriever(db, language=settings.SEARCH_LANGUAGE, top_k=settings.LEXICAL_TOP_K, owner_id=user_id)
        fusion = RRFFusion(k=settings.RRF_K)
        return RetrievalService(
            dense, lexical, fusion, reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20
        )

    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_vector_store] = lambda: test_store
    app.dependency_overrides[get_retrieval_service] = _retrieval_service_without_reranking
    app.dependency_overrides[get_current_active_user] = lambda: User(id=user_id, email="unused", is_active=True)
    client = TestClient(app)

    yield client

    app.dependency_overrides.pop(get_storage, None)
    app.dependency_overrides.pop(get_vector_store, None)
    app.dependency_overrides.pop(get_retrieval_service, None)
    app.dependency_overrides.pop(get_current_active_user, None)
    test_store.delete_collection()
    with engine.connect() as conn:
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
        conn.commit()


def test_full_hybrid_pipeline(hybrid_client):
    document_id = None
    try:
        content = (FIXTURES_DIR / "test.md").read_bytes()
        upload_response = hybrid_client.post(
            "/api/v1/documents",
            files={"file": ("hybrid-test.md", io.BytesIO(content), "text/markdown")},
        )
        assert upload_response.status_code == 201
        document_id = upload_response.json()["id"]
        assert upload_response.json()["status"] == "COMPLETED"
        assert upload_response.json()["chunk_count"] > 0

        index_response = hybrid_client.post(f"/api/v1/documents/{document_id}/index")
        assert index_response.status_code == 200
        assert index_response.json()["failed_chunks"] == 0

        search_response = hybrid_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 10})
        assert search_response.status_code == 200
        body = search_response.json()

        matched = [r for r in body["results"] if r["document_id"] == document_id]
        assert matched, "expected document did not appear in search results"

        leave_hits = [r for r in matched if r["section"] == "Leave Policy"]
        assert leave_hits, "expected chunk with section='Leave Policy' did not appear"
        assert leave_hits[0]["page_number"] == 1  # markdown = single logical page
        assert "twenty days" in leave_hits[0]["text"] or "leave" in leave_hits[0]["text"].lower()

        assert body["retrieval"]["dense_available"] is True
        assert body["retrieval"]["lexical_available"] is True
        assert body["retrieval"]["strategy"] == "hybrid_rrf"

        # Repeated query -> deterministic ordering.
        second_response = hybrid_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 10})
        first_order = [r["chunk_id"] for r in body["results"]]
        second_order = [r["chunk_id"] for r in second_response.json()["results"]]
        assert first_order == second_order

        # Re-indexing must not duplicate results.
        reindex_response = hybrid_client.post(f"/api/v1/documents/{document_id}/index")
        assert reindex_response.status_code == 200

        third_response = hybrid_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 10})
        third_matched = [r for r in third_response.json()["results"] if r["document_id"] == document_id]
        third_chunk_ids = [r["chunk_id"] for r in third_matched]
        assert len(third_chunk_ids) == len(set(third_chunk_ids)), "duplicate chunks after re-indexing"
        assert len(third_matched) == len(matched)

        # Lexical-only sanity: an exact keyword present in a different
        # section should surface that section specifically.
        expense_response = hybrid_client.post("/api/v1/search", json={"query": "reimbursement receipts", "top_k": 10})
        expense_matched = [r for r in expense_response.json()["results"] if r["document_id"] == document_id]
        assert any(r["section"] == "Expense Policy" for r in expense_matched)

        delete_response = hybrid_client.delete(f"/api/v1/documents/{document_id}")
        assert delete_response.status_code == 204
        document_id = None
    finally:
        if document_id is not None:
            with engine.connect() as conn:
                conn.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document_id})
                conn.commit()
