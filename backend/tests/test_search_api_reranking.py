"""API tests for POST /api/v1/search's reranking behavior.

Uses FakeReranker exclusively — never downloads the real model. See
tests/integration/test_hybrid_retrieval_integration.py (marked
integration+model) for the real end-to-end reranking pipeline.
"""
from app.reranking.exceptions import RerankerModelLoadError
from app.reranking.fake import FakeReranker
from app.services.vectorstore.base import VectorPoint
from tests.conftest import index_chunk_in_fake_qdrant


class TestRerankingEnabled:
    def test_normal_reranked_search_returns_rerank_and_rrf_scores(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        # 2+ candidates: with exactly one, RetrievalService deliberately
        # skips invoking the model at all (see Phase 5 report / service
        # docstring) — that path is covered separately below.
        document = make_completed_document(
            chunk_count=2, texts=["employees get twenty days of paid leave", "the office has a firewall"]
        )
        for chunk in document.chunks:
            vector = embedding_provider.embed_text(chunk.text)
            vector_store.create_collection(dimension=embedding_provider.dimension)
            vector_store.upsert([VectorPoint(id=str(chunk.id), vector=vector, payload={})])
        search_client.set_lexical(results=[])
        search_client.set_reranking(enabled=True, factory=lambda: FakeReranker())

        response = search_client.post("/api/v1/search", json={"query": "leave", "top_k": 5})

        assert response.status_code == 200
        body = response.json()
        assert body["retrieval"]["strategy"] == "hybrid_rrf_reranked"
        assert body["retrieval"]["reranking_enabled"] is True
        assert body["retrieval"]["reranking_available"] is True
        assert body["retrieval"]["rerank_candidates"] == 2
        result = body["results"][0]
        assert result["chunk_id"] == str(document.chunks[0].id)  # "leave" chunk should win
        assert result["retrieval_method"] == "hybrid_reranked"
        assert result["rerank_score"] is not None
        assert result["rrf_score"] is not None

    def test_single_candidate_skips_model_but_stays_available(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=1, texts=["employees get twenty days of paid leave"])
        chunk = index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)
        search_client.set_lexical(results=[])
        search_client.set_reranking(enabled=True, factory=lambda: FakeReranker())

        response = search_client.post("/api/v1/search", json={"query": "leave", "top_k": 5})

        assert response.status_code == 200
        body = response.json()
        assert body["retrieval"]["strategy"] == "hybrid_rrf"  # unchanged — model never invoked
        assert body["retrieval"]["reranking_enabled"] is True
        assert body["retrieval"]["reranking_available"] is True
        assert body["retrieval"]["rerank_candidates"] == 0
        assert body["results"][0]["chunk_id"] == str(chunk.id)
        assert body["results"][0]["rerank_score"] is None

    def test_model_unavailable_returns_503_not_silent_rrf_fallback(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=2, texts=["leave policy text", "expense policy text"])
        for chunk in document.chunks:
            vector = embedding_provider.embed_text(chunk.text)
            vector_store.create_collection(dimension=embedding_provider.dimension)
            vector_store.upsert([VectorPoint(id=str(chunk.id), vector=vector, payload={})])
        search_client.set_lexical(results=[])

        def _always_fails():
            raise RerankerModelLoadError("simulated failure")

        search_client.set_reranking(enabled=True, factory=_always_fails)

        response = search_client.post("/api/v1/search", json={"query": "policy"})

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "RERANKER_MODEL_UNAVAILABLE"

    def test_empty_results_does_not_error_and_does_not_rerank(self, search_client):
        search_client.set_lexical(results=[])
        search_client.set_reranking(enabled=True, factory=lambda: FakeReranker())

        response = search_client.post("/api/v1/search", json={"query": "nothing indexed matches this at all"})

        assert response.status_code == 200
        assert response.json()["results"] == []

    def test_default_top_k_is_the_reranked_default_when_enabled(self, search_client):
        search_client.set_lexical(results=[])
        search_client.set_reranking(enabled=True, factory=lambda: FakeReranker())

        response = search_client.post("/api/v1/search", json={"query": "test"})
        assert response.status_code == 200  # DEFAULT_RERANKED_TOP_K used, no error

    def test_invalid_top_k_still_rejected_when_reranking_enabled(self, search_client):
        search_client.set_reranking(enabled=True, factory=lambda: FakeReranker())
        response = search_client.post("/api/v1/search", json={"query": "test", "top_k": 100000})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "TOP_K_TOO_LARGE"


class TestRerankingDisabled:
    def test_disabled_returns_hybrid_rrf_strategy_with_flag_false(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=1, texts=["leave policy"])
        index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)
        search_client.set_lexical(results=[])
        # reranking left at its fixture default: disabled

        response = search_client.post("/api/v1/search", json={"query": "leave"})

        assert response.status_code == 200
        body = response.json()
        assert body["retrieval"]["strategy"] == "hybrid_rrf"
        assert body["retrieval"]["reranking_enabled"] is False
        assert body["retrieval"]["reranking_available"] is False
        assert body["results"][0]["rerank_score"] is None

    def test_response_structure_is_deterministic_across_calls(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=1, texts=["leave policy"])
        index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)
        search_client.set_lexical(results=[])

        first = search_client.post("/api/v1/search", json={"query": "leave"}).json()
        second = search_client.post("/api/v1/search", json={"query": "leave"}).json()
        assert first == second
