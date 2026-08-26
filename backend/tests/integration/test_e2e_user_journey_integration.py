"""End-to-end test of a complete real user journey (Phase 20), driven
entirely through the same HTTP API the frontend uses:

    register -> login -> upload -> index -> search -> ask -> citations
    -> download the cited document -> delete -> verify it's gone

This is the automated equivalent of what was manually verified live in
a real browser against this same backend during this phase (see the
Phase 9 final report) — expressed as a repeatable integration test
against real PostgreSQL + real Qdrant + the real embedding/reranker
models, with FakeGenerationProvider standing in for the LLM call itself
(deterministic, no OpenAI credentials/quota required — consistent with
every other e2e-style test in this suite, see test_ask_e2e_integration.py).

The cross-user security scenario (User A must never see User B's
content through search/ask/download/delete) has its own dedicated test:
tests/integration/test_cross_user_security_integration.py — not
duplicated here.

Skipped unless both PostgreSQL and Qdrant are reachable.
"""
import io
import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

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
def journey_client(tmp_path):
    Base.metadata.create_all(bind=engine)

    from app.core.config import get_settings

    collection_name = f"documind_journey_{uuid.uuid4().hex[:8]}"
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


def test_complete_real_user_journey(journey_client):
    client = journey_client
    email = f"journey-{uuid.uuid4().hex[:8]}@example.com"
    password = "a-fine-journey-password"

    # 1. Register
    register_response = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert register_response.status_code == 201
    assert "hashed_password" not in register_response.json()

    # 2. Login
    login_response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # /auth/me confirms the token actually authenticates as this user
    me_response = client.get("/api/v1/auth/me", headers=headers)
    assert me_response.status_code == 200
    assert me_response.json()["email"] == email

    # 3. Upload document
    content = (FIXTURES_DIR / "test.md").read_bytes()
    upload_response = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("journey-test.md", io.BytesIO(content), "text/markdown")},
    )
    assert upload_response.status_code == 201
    document = upload_response.json()
    assert document["status"] == "COMPLETED"
    document_id = document["id"]

    # 4. Index it (synchronous — see ARCHITECTURE_AUDIT.md on why there's
    # no separate "wait for processing" step to poll)
    index_response = client.post(f"/api/v1/documents/{document_id}/index", headers=headers)
    assert index_response.status_code == 200
    assert index_response.json()["failed_chunks"] == 0

    index_status = client.get(f"/api/v1/documents/{document_id}/index-status", headers=headers)
    assert index_status.status_code == 200
    assert index_status.json()["indexed"] == index_status.json()["total_chunks"]

    # 5. Search
    search_response = client.post(
        "/api/v1/search", headers=headers, json={"query": "leave policy", "top_k": 10}
    )
    assert search_response.status_code == 200
    search_body = search_response.json()
    assert any(r["document_id"] == document_id for r in search_body["results"])

    # 6. Ask AI (FakeGenerationProvider — deterministic, no OpenAI needed)
    canned_answer = "Employees receive twenty days of paid leave per year. [1]"

    def _override_rag_service(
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
        context_builder = ContextBuilder(
            context_k=settings.GENERATION_CONTEXT_K, max_context_chars=settings.MAX_CONTEXT_CHARS
        )
        return RAGService(
            retrieval_service,
            context_builder,
            generation_provider_factory=lambda: FakeGenerationProvider(response_text=canned_answer),
            generation_enabled=True,
        )

    app.dependency_overrides[get_rag_service] = _override_rag_service

    ask_response = client.post("/api/v1/ask", headers=headers, json={"query": "What is the leave policy?"})
    assert ask_response.status_code == 200
    ask_body = ask_response.json()

    # 7. Receive answer + verify citations
    assert ask_body["answer"] == canned_answer
    assert ask_body["citations"], "expected at least one citation"
    citation = ask_body["citations"][0]
    assert citation["document_id"] == document_id
    assert citation["citation_id"] == "1"

    # 8. Open the cited document (download the original file)
    download_response = client.get(f"/api/v1/documents/{document_id}/download", headers=headers)
    assert download_response.status_code == 200
    assert download_response.content == content

    # Also confirm the document metadata is reachable (what a "view
    # document" UI action would call first).
    get_response = client.get(f"/api/v1/documents/{document_id}", headers=headers)
    assert get_response.status_code == 200
    assert get_response.json()["id"] == document_id

    # 9/10. Delete, then verify it's gone
    delete_response = client.delete(f"/api/v1/documents/{document_id}", headers=headers)
    assert delete_response.status_code == 204

    verify_gone = client.get(f"/api/v1/documents/{document_id}", headers=headers)
    assert verify_gone.status_code == 404
    assert verify_gone.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    list_response = client.get("/api/v1/documents", headers=headers)
    assert list_response.status_code == 200
    assert all(item["id"] != document_id for item in list_response.json()["items"])
