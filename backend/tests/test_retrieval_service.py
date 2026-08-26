"""Unit tests for RetrievalService: dense/lexical/hybrid combinations and
partial-infrastructure-failure handling, using fakes/stubs for both
retrievers — no real Qdrant or Postgres full-text search required."""
from app.retrieval.exceptions import DenseRetrieverUnavailableError, LexicalRetrieverUnavailableError
from app.retrieval.fusion import RRFFusion
from app.retrieval.result import RetrievalResult
from app.retrieval.service import RetrievalService
from app.services.vectorstore.exceptions import VectorStoreUnavailableError


def _result(chunk_id: str, score: float, method: str) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        document_name="doc.txt",
        page_id=None,
        page_number=1,
        section=None,
        chunk_index=0,
        text=f"text {chunk_id}",
        score=score,
        retrieval_method=method,
    )


class _StubRetriever:
    def __init__(self, results=None, exc=None):
        self._results = results or []
        self._exc = exc
        self.calls = 0

    def retrieve(self, query, top_k=None):
        self.calls += 1
        if self._exc:
            raise self._exc
        return self._results


def _service(dense_results=None, lexical_results=None, dense_exc=None, lexical_exc=None):
    """Reranking disabled — these tests cover pre-reranking (Phase 4)
    dense/lexical/hybrid behavior. See test_retrieval_service_reranking.py
    for Phase 5's reranking-specific behavior."""
    dense = _StubRetriever(dense_results, dense_exc)
    lexical = _StubRetriever(lexical_results, lexical_exc)
    service = RetrievalService(
        dense,
        lexical,
        RRFFusion(k=60),
        reranker_factory=None,
        reranking_enabled=False,
        rerank_candidate_k=20,
    )
    return service, dense, lexical


def test_dense_only_when_lexical_returns_nothing():
    service, _, _ = _service(dense_results=[_result("a", 0.9, "dense")], lexical_results=[])
    outcome = service.search("query", top_k=10)

    assert outcome.strategy == "hybrid_rrf"  # both "available" (no exception), lexical just empty
    assert outcome.dense_available is True
    assert outcome.lexical_available is True
    assert len(outcome.results) == 1
    assert outcome.results[0].chunk_id == "a"


def test_lexical_only_when_dense_returns_nothing():
    service, _, _ = _service(dense_results=[], lexical_results=[_result("b", 0.5, "lexical")])
    outcome = service.search("query", top_k=10)

    assert outcome.results[0].chunk_id == "b"
    assert outcome.dense_candidates == 0
    assert outcome.lexical_candidates == 1


def test_both_retrievers_contribute_to_hybrid_results():
    service, _, _ = _service(
        dense_results=[_result("a", 0.9, "dense"), _result("b", 0.8, "dense")],
        lexical_results=[_result("b", 0.6, "lexical"), _result("c", 0.5, "lexical")],
    )
    outcome = service.search("query", top_k=10)

    assert outcome.strategy == "hybrid_rrf"
    ids = {r.chunk_id for r in outcome.results}
    assert ids == {"a", "b", "c"}
    b = next(r for r in outcome.results if r.chunk_id == "b")
    assert b.dense_rank is not None
    assert b.lexical_rank is not None


def test_dense_failure_falls_back_to_lexical_only():
    service, dense, lexical = _service(
        lexical_results=[_result("b", 0.5, "lexical")],
        dense_exc=VectorStoreUnavailableError("qdrant down"),
    )
    outcome = service.search("query", top_k=10)

    assert outcome.strategy == "lexical_only"
    assert outcome.dense_available is False
    assert outcome.lexical_available is True
    assert len(outcome.results) == 1
    assert outcome.results[0].chunk_id == "b"
    assert outcome.results[0].retrieval_method == "lexical"


def test_lexical_failure_falls_back_to_dense_only():
    service, dense, lexical = _service(
        dense_results=[_result("a", 0.9, "dense")],
        lexical_exc=LexicalRetrieverUnavailableError("postgres down"),
    )
    outcome = service.search("query", top_k=10)

    assert outcome.strategy == "dense_only"
    assert outcome.dense_available is True
    assert outcome.lexical_available is False
    assert len(outcome.results) == 1
    assert outcome.results[0].retrieval_method == "dense"


def test_postgres_down_makes_dense_unavailable_too_not_just_lexical():
    """PostgreSQL being down breaks dense retrieval's metadata-resolution
    step, not just lexical search — both retrievers must degrade, and the
    search still returns 200 with an honest 'nothing available' rather
    than a raw exception."""
    service, _, _ = _service(
        dense_exc=DenseRetrieverUnavailableError("postgres down"),
        lexical_exc=LexicalRetrieverUnavailableError("postgres down"),
    )
    outcome = service.search("query", top_k=10)

    assert outcome.strategy == "unavailable"
    assert outcome.dense_available is False
    assert outcome.lexical_available is False
    assert outcome.results == []


def test_both_unavailable_returns_empty_results_not_an_error():
    service, _, _ = _service(
        dense_exc=VectorStoreUnavailableError("qdrant down"),
        lexical_exc=LexicalRetrieverUnavailableError("postgres down"),
    )
    outcome = service.search("query", top_k=10)

    assert outcome.strategy == "unavailable"
    assert outcome.dense_available is False
    assert outcome.lexical_available is False
    assert outcome.results == []


def test_empty_corpus_returns_empty_results_not_fabricated():
    service, _, _ = _service(dense_results=[], lexical_results=[])
    outcome = service.search("query", top_k=10)

    assert outcome.results == []
    assert outcome.dense_available is True
    assert outcome.lexical_available is True
    assert outcome.strategy == "hybrid_rrf"


def test_duplicate_overlap_produces_no_duplicate_chunks():
    service, _, _ = _service(
        dense_results=[_result("shared", 0.9, "dense")],
        lexical_results=[_result("shared", 0.5, "lexical")],
    )
    outcome = service.search("query", top_k=10)

    assert len(outcome.results) == 1
    assert outcome.results[0].chunk_id == "shared"
    assert outcome.results[0].dense_score == 0.9
    assert outcome.results[0].lexical_score == 0.5


def test_top_k_limits_final_results():
    dense_results = [_result(f"d{i}", 1.0 - i * 0.01, "dense") for i in range(20)]
    service, _, _ = _service(dense_results=dense_results, lexical_results=[])
    outcome = service.search("query", top_k=3)

    assert len(outcome.results) == 3


def test_timings_are_recorded():
    service, _, _ = _service(dense_results=[_result("a", 0.9, "dense")], lexical_results=[])
    outcome = service.search("query", top_k=10)

    assert outcome.timings.dense_ms >= 0
    assert outcome.timings.lexical_ms >= 0
    assert outcome.timings.fusion_ms >= 0
    assert outcome.timings.total_ms >= 0
