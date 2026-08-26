"""End-to-end /ask (RAG answer) integration tests.

Real PostgreSQL + real Qdrant + the real, configured embedding model +
the real, configured reranker model:

    upload -> ingest -> index -> POST /api/v1/ask -> dense + lexical
    -> RRF -> cross-encoder -> context -> prompt -> generation -> answer + citations

Two variants:
  - test_full_ask_pipeline_with_fake_generation: generation is swapped
    for FakeGenerationProvider, so this fully validates the retrieval/
    context/citation abstraction end to end without depending on LLM
    credentials or quota.
  - test_full_ask_pipeline_with_real_llm (marked `llm`): uses the real,
    configured OpenAI provider. Skipped if OPENAI_API_KEY isn't set, and
    reports (via skip, not a fabricated pass) if the key has no quota —
    see test_generation_provider_real.py for the same pattern.

Skipped unless both PostgreSQL and Qdrant are reachable; also downloads/
loads the real embedding + reranker models (marked `model`).
"""
import io
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from fastapi import Depends

from app.api.deps import _build_retrieval_service, get_current_active_user, get_rag_service
from app.db.base_models import Base
from app.db.database import engine, get_db
from app.embedding.base import EmbeddingProvider
from app.embedding.factory import get_embedding_provider
from app.generation.context import ContextBuilder
from app.generation.fake import FakeGenerationProvider
from app.generation.service import RAGService
from app.main import app
from app.models.user import User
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
def ask_e2e_client(tmp_path, authed_as):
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
    app.dependency_overrides.pop(get_rag_service, None)
    test_store.delete_collection()


def _override_rag_service_with_fake_generation(response_text: str) -> None:
    """RAGService calls its generation_provider_factory directly (not via
    FastAPI Depends — see api/deps.py's docstring for why), so
    `app.dependency_overrides[get_generation_provider]` has no effect on
    it. The only way to substitute a fake provider is to override
    get_rag_service itself — reusing the real _build_retrieval_service
    helper (so dense+lexical+RRF+the real reranker are still genuinely
    exercised) and swapping only the generation factory."""

    def _override(
        db=Depends(get_db),
        embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
        vector_store: VectorStore = Depends(get_vector_store),
        current_user: User = Depends(get_current_active_user),
    ) -> RAGService:
        from app.core.config import get_settings

        settings = get_settings()
        retrieval_service = _build_retrieval_service(
            db, embedding_provider, vector_store, settings, current_user.id
        )
        context_builder = ContextBuilder(context_k=settings.GENERATION_CONTEXT_K, max_context_chars=settings.MAX_CONTEXT_CHARS)
        return RAGService(
            retrieval_service,
            context_builder,
            generation_provider_factory=lambda: FakeGenerationProvider(response_text=response_text),
            generation_enabled=True,
        )

    app.dependency_overrides[get_rag_service] = _override


def _upload_and_index(client) -> str:
    content = (FIXTURES_DIR / "test.md").read_bytes()
    upload_response = client.post(
        "/api/v1/documents",
        files={"file": ("ask-e2e-test.md", io.BytesIO(content), "text/markdown")},
    )
    assert upload_response.status_code == 201
    document_id = upload_response.json()["id"]
    assert upload_response.json()["chunk_count"] > 0

    index_response = client.post(f"/api/v1/documents/{document_id}/index")
    assert index_response.status_code == 200
    assert index_response.json()["failed_chunks"] == 0

    return document_id


def _cleanup(document_id: str | None) -> None:
    if document_id is None:
        return
    with engine.connect() as conn:
        conn.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document_id})
        conn.commit()


def test_full_ask_pipeline_with_fake_generation(ask_e2e_client):
    """Validates the full real retrieval/rerank/context/citation pipeline
    without depending on LLM credentials or quota (see module docstring)."""
    canned_answer = "Employees receive twenty days of paid leave per year. [1]"
    _override_rag_service_with_fake_generation(canned_answer)

    document_id = None
    try:
        document_id = _upload_and_index(ask_e2e_client)

        response = ask_e2e_client.post("/api/v1/ask", json={"query": "What is the leave policy?"})
        assert response.status_code == 200
        body = response.json()

        assert body["answer"] == canned_answer
        assert body["citations"], "expected at least one citation"
        assert body["generation"]["model"] == "fake-generation-model"

        matched = [c for c in body["citations"] if c["document_id"] == document_id]
        assert matched, "expected document did not appear in citations"
        leave_citations = [c for c in matched if c["section"] == "Leave Policy"]
        assert leave_citations, "expected a citation with section='Leave Policy'"
        assert leave_citations[0]["page_number"] == 1

        assert body["retrieval"]["strategy"] in ("hybrid_rrf_reranked", "hybrid_rrf")

        # Repeated query -> deterministic citation ordering.
        second = ask_e2e_client.post("/api/v1/ask", json={"query": "What is the leave policy?"})
        assert [c["citation_id"] for c in body["citations"]] == [
            c["citation_id"] for c in second.json()["citations"]
        ]

        # No-context query must not fabricate an answer.
        empty_response = ask_e2e_client.post(
            "/api/v1/ask", json={"query": "zzzznonexistentqueryyy completely unrelated to anything indexed"}
        )
        assert empty_response.status_code == 200
        empty_body = empty_response.json()
        if not empty_body["citations"]:
            assert empty_body["answer"] == "I couldn't find relevant information in the available documents."
            assert empty_body["generation"] is None
    finally:
        _cleanup(document_id)


@pytest.mark.llm
@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")
def test_full_ask_pipeline_with_real_llm(ask_e2e_client):
    """Full pipeline against the real, configured OpenAI provider.

    If the configured key has no available quota, this is reported via
    skip (not a fabricated pass) — see test_generation_provider_real.py
    for the same pattern and rationale.
    """
    document_id = None
    try:
        document_id = _upload_and_index(ask_e2e_client)

        response = ask_e2e_client.post("/api/v1/ask", json={"query": "What is the leave policy?"})

        if response.status_code == 503 and response.json()["error"]["code"] == "GENERATION_RATE_LIMITED":
            pytest.skip("OPENAI_API_KEY has no available quota — see test docstring")

        assert response.status_code == 200
        body = response.json()

        assert body["answer"].strip()
        assert body["citations"]
        assert body["generation"]["model"]
        assert body["generation"]["latency_ms"] is not None and body["generation"]["latency_ms"] > 0

        # The grounded answer should reference the leave-policy figure
        # that's actually in the fixture, not a hallucinated one.
        assert "20" in body["answer"] or "twenty" in body["answer"].lower()

        # At least one citation marker should appear in the answer text,
        # per the system prompt's citation requirement.
        assert any(f"[{c['citation_id']}]" in body["answer"] for c in body["citations"])
    finally:
        _cleanup(document_id)
