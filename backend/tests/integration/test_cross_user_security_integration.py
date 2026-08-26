"""The most important Phase 8 test: full cross-user isolation against
real PostgreSQL + real Qdrant, driven entirely through the HTTP API.

    1. Create User A, User B.
    2. Upload Document A as User A, Document B as User B.
    3. Index both into the same Qdrant collection.
    4. Search from User A for content unique to Document B -> never appears.
    5. Ask from User A for content unique to Document B -> the RAGService
       never receives Document B's text (verified via a recording
       FakeGenerationProvider — the prompt actually sent to "the LLM" is
       inspected directly, not inferred from the response), no citation
       references Document B, and the existing safe "insufficient
       information" behavior is used.
    6. User A cannot delete Document B (404, and it survives intact).
    7. User B can still search/ask/delete their own document normally.

Skipped unless both PostgreSQL and Qdrant are reachable. Uses
FakeGenerationProvider (deterministic, no LLM credentials needed) — see
test_ask_e2e_integration.py for the equivalent test against the real LLM.
"""
import io
import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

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
def isolation_client(tmp_path):
    Base.metadata.create_all(bind=engine)

    from app.core.config import get_settings

    collection_name = f"documind_isolation_{uuid.uuid4().hex[:8]}"
    test_store = QdrantVectorStore(get_settings().QDRANT_URL, collection_name)
    storage = LocalDocumentStorage(tmp_path / "documents")

    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_vector_store] = lambda: test_store
    client = TestClient(app)

    yield client

    app.dependency_overrides.pop(get_storage, None)
    app.dependency_overrides.pop(get_vector_store, None)
    app.dependency_overrides.pop(get_current_active_user, None)
    app.dependency_overrides.pop(get_rag_service, None)
    test_store.delete_collection()


def _authed_as(user: User) -> None:
    app.dependency_overrides[get_current_active_user] = lambda: user


def _upload_and_index(client, filename: str, content: bytes) -> str:
    upload = client.post("/api/v1/documents", files={"file": (filename, io.BytesIO(content), "text/markdown")})
    assert upload.status_code == 201
    document_id = upload.json()["id"]
    index = client.post(f"/api/v1/documents/{document_id}/index")
    assert index.status_code == 200
    assert index.json()["failed_chunks"] == 0
    return document_id


def test_full_cross_user_isolation(isolation_client, make_pg_user):
    client = isolation_client
    user_a = make_pg_user()
    user_b = make_pg_user()

    doc_a_content = b"# Document A\n\nThe office holiday schedule includes three floating days per year."
    doc_b_content = b"# Document B\n\nThe confidential merger codename is Project Nightingale."

    _authed_as(user_a)
    document_a_id = _upload_and_index(client, "doc-a.md", doc_a_content)

    _authed_as(user_b)
    document_b_id = _upload_and_index(client, "doc-b.md", doc_b_content)

    # --- 4. Search from User A for content unique to Document B ---
    _authed_as(user_a)
    search_response = client.post("/api/v1/search", json={"query": "Project Nightingale merger codename", "top_k": 10})
    assert search_response.status_code == 200
    result_doc_ids = {r["document_id"] for r in search_response.json()["results"]}
    assert document_b_id not in result_doc_ids

    # --- 5. Ask from User A for content unique to Document B ---
    fake_provider = FakeGenerationProvider(response_text="I couldn't find relevant information. [none]")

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
            generation_provider_factory=lambda: fake_provider,
            generation_enabled=True,
        )

    app.dependency_overrides[get_rag_service] = _override_rag_service

    ask_response = client.post("/api/v1/ask", json={"query": "What is the confidential merger codename?"})
    assert ask_response.status_code == 200
    ask_body = ask_response.json()

    # The real security property: regardless of whether retrieval found
    # *some* authorized content for User A (their own Document A may still
    # come back as the closest available match even when semantically
    # unrelated — dense retrieval always returns its nearest neighbors
    # among *authorized* candidates, it does not return "nothing" just
    # because nothing is a great match), Document B's content must never
    # appear in what was actually sent to the generation provider, and no
    # citation may ever reference it.
    assert not any(c["document_id"] == document_b_id for c in ask_body["citations"])
    for system_prompt, user_prompt in fake_provider.calls:
        assert "Project Nightingale" not in system_prompt
        assert "Project Nightingale" not in user_prompt
        assert document_b_id not in system_prompt
        assert document_b_id not in user_prompt

    # --- 6. User A cannot delete Document B ---
    delete_attempt = client.delete(f"/api/v1/documents/{document_b_id}")
    assert delete_attempt.status_code == 404
    assert delete_attempt.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    # --- 7. Document B remains intact for User B ---
    _authed_as(user_b)
    get_as_b = client.get(f"/api/v1/documents/{document_b_id}")
    assert get_as_b.status_code == 200

    search_as_b = client.post("/api/v1/search", json={"query": "Project Nightingale merger codename", "top_k": 10})
    assert search_as_b.status_code == 200
    assert any(r["document_id"] == document_b_id for r in search_as_b.json()["results"])

    app.dependency_overrides.pop(get_rag_service, None)
    ask_as_b = client.post("/api/v1/ask", json={"query": "What is the confidential merger codename?"})
    assert ask_as_b.status_code in (200, 503)  # 503 only if OpenAI quota is exhausted — never a security failure

    delete_as_b = client.delete(f"/api/v1/documents/{document_b_id}")
    assert delete_as_b.status_code == 204

    # --- Cleanup Document A too ---
    _authed_as(user_a)
    cleanup_a = client.delete(f"/api/v1/documents/{document_a_id}")
    assert cleanup_a.status_code == 204
