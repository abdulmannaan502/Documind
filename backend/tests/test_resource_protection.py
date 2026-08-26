"""Tests for concurrency-limit wiring into RetrievalService/RAGService
and the resulting 429 API behavior (Phase 7G)."""
import pytest

from app.core.concurrency import ConcurrencyLimiter, TooManyConcurrentRequestsError
from app.generation.context import ContextBuilder
from app.generation.fake import FakeGenerationProvider
from app.generation.service import RAGService
from app.retrieval.fusion import RRFFusion
from app.retrieval.result import RetrievalResult
from app.retrieval.service import RetrievalService


def _result(chunk_id: str) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id, document_id="d1", document_name="doc.txt", page_id=None, page_number=1,
        section=None, chunk_index=0, text="text", score=0.5, retrieval_method="dense",
    )


class _StubRetriever:
    def __init__(self, results):
        self._results = results

    def retrieve(self, query, top_k=None):
        return self._results


class TestRetrievalServiceEmbeddingLimit:
    def test_exhausted_embedding_limiter_raises_too_many_requests(self):
        limiter = ConcurrencyLimiter("embedding", max_concurrent=1)
        service = RetrievalService(
            _StubRetriever([_result("a")]), _StubRetriever([]), RRFFusion(k=60),
            reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20,
            embedding_limiter=limiter,
        )
        with limiter.acquire():  # simulate another in-flight request already holding the slot
            with pytest.raises(TooManyConcurrentRequestsError):
                service.search("query", top_k=5)

    def test_no_limiter_means_no_limiting_default_backward_compatible(self):
        # Existing callers that don't pass embedding_limiter/rerank_limiter
        # must behave exactly as before Phase 7.
        service = RetrievalService(
            _StubRetriever([_result("a")]), _StubRetriever([]), RRFFusion(k=60),
            reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20,
        )
        outcome = service.search("query", top_k=5)
        assert len(outcome.results) == 1


class TestRAGServiceGenerationLimit:
    def _service(self, limiter=None):
        retrieval_service = RetrievalService(
            _StubRetriever([_result("a")]), _StubRetriever([]), RRFFusion(k=60),
            reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20,
        )
        context_builder = ContextBuilder(context_k=5, max_context_chars=6000)
        return RAGService(
            retrieval_service, context_builder,
            generation_provider_factory=lambda: FakeGenerationProvider(),
            generation_enabled=True, generation_limiter=limiter,
        )

    def test_exhausted_generation_limiter_raises_too_many_requests(self):
        limiter = ConcurrencyLimiter("generation", max_concurrent=1)
        service = self._service(limiter)
        with limiter.acquire():
            with pytest.raises(TooManyConcurrentRequestsError):
                service.ask("query", top_k=5)

    def test_no_limiter_means_no_limiting(self):
        service = self._service(limiter=None)
        outcome = service.ask("query", top_k=5)
        assert outcome.answer


class _NoopLexical:
    def retrieve(self, query, top_k=None):
        return []


class TestAPIReturns429:
    def test_search_returns_429_when_embedding_limiter_exhausted(self, db_session, embedding_provider, vector_store):
        from fastapi.testclient import TestClient

        from app.api.deps import get_retrieval_service
        from app.db.database import get_db
        from app.main import app
        from app.retrieval.dense import DenseRetriever

        limiter = ConcurrencyLimiter("embedding", max_concurrent=1)

        def _override_retrieval_service():
            import uuid

            dense = DenseRetriever(db_session, embedding_provider, vector_store, top_k=20, owner_id=uuid.uuid4())
            return RetrievalService(
                dense, _NoopLexical(), RRFFusion(k=60),
                reranker_factory=None, reranking_enabled=False,
                rerank_candidate_k=20, embedding_limiter=limiter,
            )

        app.dependency_overrides[get_db] = lambda: db_session
        app.dependency_overrides[get_retrieval_service] = _override_retrieval_service
        try:
            client = TestClient(app)
            with limiter.acquire():
                response = client.post("/api/v1/search", json={"query": "test"})
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "TOO_MANY_CONCURRENT_REQUESTS"
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_retrieval_service, None)
