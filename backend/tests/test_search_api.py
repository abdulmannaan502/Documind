"""API tests for POST /api/v1/search (Phase 4 behavior — reranking left
disabled via the `search_client` fixture's default). See
test_search_api_reranking.py for Phase 5's reranking-specific API tests.

Dense retrieval runs "for real" against the fake embedding provider +
fake Qdrant + the SQLite test database (its logic is dialect-agnostic —
plain SELECTs by id). Lexical retrieval is stubbed per-test: the real
LexicalRetriever needs genuine PostgreSQL full-text search, which SQLite
cannot provide — see tests/integration/test_lexical_retrieval_integration.py
and tests/integration/test_hybrid_retrieval_integration.py for that.
"""
from app.retrieval.result import RetrievalResult
from tests.conftest import index_chunk_in_fake_qdrant


class TestSearchEndpoint:
    def test_search_returns_dense_results(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=1, texts=["employees get twenty days of paid leave"])
        chunk = index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)

        response = search_client.post("/api/v1/search", json={"query": "leave policy", "top_k": 5})

        assert response.status_code == 200
        body = response.json()
        assert body["query"] == "leave policy"
        assert len(body["results"]) == 1
        assert body["results"][0]["chunk_id"] == str(chunk.id)
        assert body["results"][0]["document_id"] == str(document.id)
        assert "text" in body["results"][0]
        assert body["retrieval"]["dense_available"] is True

    def test_search_response_never_exposes_raw_vectors(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=1)
        index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)

        response = search_client.post("/api/v1/search", json={"query": "anything"})
        body_text = response.text
        assert '"vector"' not in body_text
        assert '"embedding"' not in body_text

    def test_empty_query_is_rejected(self, search_client):
        response = search_client.post("/api/v1/search", json={"query": ""})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_whitespace_only_query_is_rejected(self, search_client):
        response = search_client.post("/api/v1/search", json={"query": "   "})
        assert response.status_code == 422

    def test_no_results_returns_empty_list_not_fabricated(self, search_client):
        response = search_client.post("/api/v1/search", json={"query": "nothing indexed matches this"})
        assert response.status_code == 200
        assert response.json()["results"] == []

    def test_top_k_within_limit_is_accepted(self, search_client):
        response = search_client.post("/api/v1/search", json={"query": "test", "top_k": 50})
        assert response.status_code == 200

    def test_absurd_top_k_is_rejected(self, search_client):
        response = search_client.post("/api/v1/search", json={"query": "test", "top_k": 100000})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "TOP_K_TOO_LARGE"

    def test_default_top_k_used_when_omitted(self, search_client):
        response = search_client.post("/api/v1/search", json={"query": "test"})
        assert response.status_code == 200

    def test_lexical_failure_still_returns_dense_results(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        from app.retrieval.exceptions import LexicalRetrieverUnavailableError

        document = make_completed_document(chunk_count=1, texts=["some indexed content"])
        index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)
        search_client.set_lexical(exc=LexicalRetrieverUnavailableError("postgres down"))

        response = search_client.post("/api/v1/search", json={"query": "content"})

        assert response.status_code == 200
        body = response.json()
        assert body["retrieval"]["strategy"] == "dense_only"
        assert body["retrieval"]["lexical_available"] is False
        assert body["retrieval"]["dense_available"] is True
        assert len(body["results"]) == 1

    def test_hybrid_results_include_both_retrieval_scores(
        self, search_client, make_completed_document, vector_store, embedding_provider
    ):
        document = make_completed_document(chunk_count=1, texts=["shared chunk text"])
        chunk = index_chunk_in_fake_qdrant(document, vector_store, embedding_provider)

        lexical_hit = RetrievalResult(
            chunk_id=str(chunk.id),
            document_id=str(document.id),
            document_name=document.original_filename,
            page_id=None,
            page_number=1,
            section=None,
            chunk_index=0,
            text=chunk.text,
            score=0.7,
            retrieval_method="lexical",
            lexical_rank=1,
            lexical_score=0.7,
        )
        search_client.set_lexical(results=[lexical_hit])

        response = search_client.post("/api/v1/search", json={"query": "shared"})

        assert response.status_code == 200
        body = response.json()
        assert body["retrieval"]["strategy"] == "hybrid_rrf"
        result = body["results"][0]
        assert result["retrieval_method"] == "hybrid"
        assert result["dense_score"] is not None
        assert result["lexical_score"] == 0.7
