"""Shared test fixtures.

Document/indexing API tests run against an in-memory SQLite database, a
temp-directory-backed local storage instance, a deterministic fake
embedding provider, and an in-memory fake vector store — no external
services, no model download. See tests/integration/ for tests against
real PostgreSQL and Qdrant, and test_embedding_provider_real.py (marked
`model`) for tests against the real embedding model.
"""
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import (
    get_current_active_user,
    get_indexing_service,
    get_ingestion_service,
    get_rag_service,
    get_retrieval_service,
)
from app.core.security import hash_password
from app.db.base_models import Base
from app.db.database import get_db
from app.embedding.fake import FakeEmbeddingProvider
from app.generation.context import ContextBuilder
from app.generation.fake import FakeGenerationProvider
from app.generation.service import RAGService
from app.indexing.service import IndexingService
from app.ingestion.service import IngestionService
from app.main import app
from app.models.document import Document, DocumentChunk, DocumentPage, DocumentStatus
from app.models.user import User
from app.retrieval.dense import DenseRetriever
from app.retrieval.fusion import RRFFusion
from app.retrieval.service import RetrievalService
from app.services.storage.local import LocalDocumentStorage
from app.services.vectorstore.base import VectorPoint
from app.services.vectorstore.fake import FakeVectorStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def db_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # SQLite ignores FK constraints (including ON DELETE CASCADE) unless
    # explicitly told to enforce them per connection — PostgreSQL enforces
    # them natively, so this only matters for these in-memory test runs.
    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine) -> Session:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def storage(tmp_path) -> LocalDocumentStorage:
    return LocalDocumentStorage(tmp_path / "documents")


@pytest.fixture
def embedding_provider() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimension=8, model_name="fake-embedding-model")


@pytest.fixture
def vector_store() -> FakeVectorStore:
    return FakeVectorStore()


@pytest.fixture
def ingestion_service(db_session, storage) -> IngestionService:
    return IngestionService(db_session, storage)


@pytest.fixture
def indexing_service(db_session, embedding_provider, vector_store) -> IndexingService:
    return IndexingService(db_session, embedding_provider, vector_store)


@pytest.fixture
def make_user(db_session):
    """Factory fixture: create and commit a User row with a real Argon2
    hash (so login-path tests can authenticate against it)."""

    def _make(*, email: str | None = None, password: str = "correct horse battery staple") -> User:
        user = User(
            email=email or f"{uuid.uuid4().hex}@example.com",
            hashed_password=hash_password(password),
            is_active=True,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return _make


@pytest.fixture
def test_user(make_user) -> User:
    """The default authenticated user used by the `client`/`search_client`/
    `ask_client` fixtures below — most endpoint tests don't care which
    user is making the request, just that *a* real, authenticated user is."""
    return make_user()


@pytest.fixture
def make_completed_document(db_session, test_user):
    """Factory fixture: create a COMPLETED Document with a page and N chunks,
    without going through the real ingestion pipeline. Owned by `test_user`
    unless a different owner_id is passed."""

    def _make(*, chunk_count: int = 3, texts: list[str] | None = None, owner_id=None) -> Document:
        document = Document(
            filename=f"{uuid.uuid4().hex}.txt",
            original_filename="fixture.txt",
            content_type="text/plain",
            file_size=1234,
            checksum=uuid.uuid4().hex,
            status=DocumentStatus.COMPLETED,
            owner_id=owner_id if owner_id is not None else test_user.id,
        )
        db_session.add(document)
        db_session.flush()

        page = DocumentPage(document_id=document.id, page_number=1, text="fixture page text")
        db_session.add(page)
        db_session.flush()

        texts = texts or [f"chunk text number {i}" for i in range(chunk_count)]
        for i, text in enumerate(texts):
            db_session.add(
                DocumentChunk(
                    document_id=document.id,
                    page_id=page.id,
                    chunk_index=i,
                    text=text,
                    character_count=len(text),
                    chunk_metadata={
                        "document_id": str(document.id),
                        "document_name": document.original_filename,
                        "page_number": 1,
                        "section": None,
                        "chunk_index": i,
                    },
                )
            )
        db_session.commit()
        db_session.refresh(document)
        return document

    return _make


@pytest.fixture(autouse=True)
def _reset_auth_rate_limiter():
    """get_auth_rate_limiter() is process-wide (lru_cache'd, same as the
    Phase 7 concurrency limiters) — without a reset, attempts made by one
    test's TestClient(host="testclient") count against the next test's
    quota, since TestClient's default client IP is the same literal
    string in every test. Clearing the cache before each test gives every
    test a fresh limiter, matching how a real deployment isolates clients
    by real IP."""
    from app.core.concurrency import get_auth_rate_limiter

    get_auth_rate_limiter.cache_clear()


@pytest.fixture
def auth_client(db_session):
    """A TestClient with only get_db overridden (real db_session) — no
    auth override, so /auth/register, /auth/login, and Authorization
    header handling all go through the real code path. Use this (not
    `client`) for anything testing authentication itself."""

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def client(db_session, storage, embedding_provider, vector_store, test_user):
    def _override_get_db():
        yield db_session

    def _override_get_ingestion_service():
        return IngestionService(db_session, storage)

    def _override_get_indexing_service():
        return IndexingService(db_session, embedding_provider, vector_store)

    def _override_get_current_active_user():
        return test_user

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_ingestion_service] = _override_get_ingestion_service
    app.dependency_overrides[get_indexing_service] = _override_get_indexing_service
    app.dependency_overrides[get_current_active_user] = _override_get_current_active_user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_indexing_service, None)
        app.dependency_overrides.pop(get_current_active_user, None)


@pytest.fixture
def client_with_tiny_upload_limit(db_session, storage, embedding_provider, vector_store, test_user):
    """Same as `client`, but the effective max upload size is 10 bytes —
    used to exercise the "file too large" path without a huge fixture."""

    def _override_get_db():
        yield db_session

    def _override_get_ingestion_service():
        service = IngestionService(db_session, storage)
        service._max_upload_size_bytes = 10
        return service

    def _override_get_indexing_service():
        return IndexingService(db_session, embedding_provider, vector_store)

    def _override_get_current_active_user():
        return test_user

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_ingestion_service] = _override_get_ingestion_service
    app.dependency_overrides[get_indexing_service] = _override_get_indexing_service
    app.dependency_overrides[get_current_active_user] = _override_get_current_active_user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ingestion_service, None)
        app.dependency_overrides.pop(get_indexing_service, None)
        app.dependency_overrides.pop(get_current_active_user, None)


class _StubLexicalRetriever:
    def __init__(self, results=None, exc=None):
        self._results = results or []
        self._exc = exc

    def retrieve(self, query, top_k=None):
        if self._exc:
            raise self._exc
        return self._results


@pytest.fixture
def search_client(db_session, embedding_provider, vector_store, test_user):
    """Like `client`, but also wires POST /search to a DenseRetriever
    backed by the shared fakes, with the lexical side stubbed via
    `set_lexical` and reranking (disabled by default, using FakeReranker
    when enabled — never the real model) via `set_reranking`. Authorized
    as `test_user` — override `test_client.owner_id` (via `set_owner`) to
    exercise cross-user authorization scenarios."""
    state = {
        "lexical": _StubLexicalRetriever(),
        "reranker_factory": None,
        "reranking_enabled": False,
        "owner_id": test_user.id,
    }

    def _override():
        dense = DenseRetriever(db_session, embedding_provider, vector_store, top_k=20, owner_id=state["owner_id"])
        return RetrievalService(
            dense,
            state["lexical"],
            RRFFusion(k=60),
            reranker_factory=state["reranker_factory"],
            reranking_enabled=state["reranking_enabled"],
            rerank_candidate_k=20,
        )

    def _override_get_current_active_user():
        return test_user

    app.dependency_overrides[get_retrieval_service] = _override
    app.dependency_overrides[get_current_active_user] = _override_get_current_active_user
    try:
        test_client = TestClient(app)
        test_client.set_lexical = lambda results=None, exc=None: state.update(
            lexical=_StubLexicalRetriever(results, exc)
        )

        def _set_reranking(enabled=True, factory=None):
            state["reranking_enabled"] = enabled
            state["reranker_factory"] = factory

        test_client.set_reranking = _set_reranking
        test_client.set_owner = lambda owner_id: state.update(owner_id=owner_id)
        yield test_client
    finally:
        app.dependency_overrides.pop(get_retrieval_service, None)
        app.dependency_overrides.pop(get_current_active_user, None)


def index_chunk_in_fake_qdrant(document, vector_store, embedding_provider):
    chunk = document.chunks[0]
    vector = embedding_provider.embed_text(chunk.text)
    vector_store.create_collection(dimension=embedding_provider.dimension)
    vector_store.upsert([VectorPoint(id=str(chunk.id), vector=vector, payload={})])
    return chunk


@pytest.fixture
def ask_client(db_session, embedding_provider, vector_store, test_user):
    """Like `search_client`, but wires POST /ask to a RAGService backed by
    the shared fakes — dense via DenseRetriever+fakes, lexical stubbed via
    `set_lexical`, generation via FakeGenerationProvider (settable via
    `set_generation`), reranking left disabled unless `set_reranking` is used.
    Authorized as `test_user` — override via `set_owner` for cross-user tests.
    """
    state = {
        "lexical": _StubLexicalRetriever(),
        "reranker_factory": None,
        "reranking_enabled": False,
        "generation_factory": lambda: FakeGenerationProvider(),
        "generation_enabled": True,
        "context_k": 5,
        "max_context_chars": 6000,
        "owner_id": test_user.id,
    }

    def _override():
        dense = DenseRetriever(db_session, embedding_provider, vector_store, top_k=20, owner_id=state["owner_id"])
        retrieval_service = RetrievalService(
            dense,
            state["lexical"],
            RRFFusion(k=60),
            reranker_factory=state["reranker_factory"],
            reranking_enabled=state["reranking_enabled"],
            rerank_candidate_k=20,
        )
        context_builder = ContextBuilder(context_k=state["context_k"], max_context_chars=state["max_context_chars"])
        return RAGService(
            retrieval_service,
            context_builder,
            generation_provider_factory=state["generation_factory"],
            generation_enabled=state["generation_enabled"],
        )

    def _override_get_current_active_user():
        return test_user

    app.dependency_overrides[get_rag_service] = _override
    app.dependency_overrides[get_current_active_user] = _override_get_current_active_user
    try:
        test_client = TestClient(app)
        test_client.set_lexical = lambda results=None, exc=None: state.update(
            lexical=_StubLexicalRetriever(results, exc)
        )
        test_client.set_generation = lambda factory=None, enabled=True: state.update(
            generation_factory=factory or (lambda: FakeGenerationProvider()), generation_enabled=enabled
        )
        test_client.set_context_limits = lambda context_k=None, max_context_chars=None: state.update(
            {k: v for k, v in {"context_k": context_k, "max_context_chars": max_context_chars}.items() if v is not None}
        )
        test_client.set_owner = lambda owner_id: state.update(owner_id=owner_id)
        yield test_client
    finally:
        app.dependency_overrides.pop(get_rag_service, None)
        app.dependency_overrides.pop(get_current_active_user, None)
