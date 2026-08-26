"""Unit tests for RetrievalService's reranking stage — when it does and
doesn't invoke the reranker, and how failures/metadata are handled.
Uses FakeReranker and stub retrievers; no real model, Qdrant, or
Postgres full-text search."""
import pytest

from app.reranking.exceptions import RerankerModelLoadError
from app.reranking.fake import FakeReranker
from app.retrieval.fusion import RRFFusion
from app.retrieval.result import RetrievalResult
from app.retrieval.service import RetrievalService


def _result(chunk_id: str, text: str, score: float = 0.5, method: str = "dense") -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        document_name="doc.txt",
        page_id=None,
        page_number=1,
        section=None,
        chunk_index=0,
        text=text,
        score=score,
        retrieval_method=method,
    )


class _StubRetriever:
    def __init__(self, results=None):
        self._results = results or []
        self.call_count = 0

    def retrieve(self, query, top_k=None):
        self.call_count += 1
        return self._results


class _CountingRerankerFactory:
    """Tracks whether/how many times the factory (i.e. the lazy model
    load) was actually invoked."""

    def __init__(self, reranker=None):
        self.reranker = reranker or FakeReranker()
        self.call_count = 0

    def __call__(self):
        self.call_count += 1
        return self.reranker


class _AlwaysFailsRerankerFactory:
    def __call__(self):
        raise RerankerModelLoadError("simulated model load failure")


def _service(dense_results, lexical_results, *, reranking_enabled, reranker_factory, rerank_candidate_k=20):
    dense = _StubRetriever(dense_results)
    lexical = _StubRetriever(lexical_results)
    service = RetrievalService(
        dense,
        lexical,
        RRFFusion(k=60),
        reranker_factory=reranker_factory,
        reranking_enabled=reranking_enabled,
        rerank_candidate_k=rerank_candidate_k,
    )
    return service, dense, lexical


def test_reranking_enabled_passes_rrf_candidates_to_reranker():
    factory = _CountingRerankerFactory()
    dense = [_result("a", "leave policy allows twenty days", score=0.9)]
    lexical = [_result("b", "firewall rules", score=0.4, method="lexical")]

    service, _, _ = _service(dense, lexical, reranking_enabled=True, reranker_factory=factory)
    outcome = service.search("leave policy", top_k=10)

    assert factory.call_count == 1
    assert outcome.strategy == "hybrid_rrf_reranked"
    assert outcome.reranking_enabled is True
    assert outcome.reranking_available is True
    assert outcome.rerank_candidates == 2
    assert all(r.rerank_score is not None for r in outcome.results)
    assert all(r.rrf_score is not None for r in outcome.results)


def test_reranking_disabled_never_calls_the_reranker():
    factory = _CountingRerankerFactory()
    dense = [_result("a", "leave policy", score=0.9)]

    service, _, _ = _service(dense, [], reranking_enabled=False, reranker_factory=factory)
    outcome = service.search("leave policy", top_k=10)

    assert factory.call_count == 0
    assert outcome.strategy == "hybrid_rrf"
    assert outcome.reranking_enabled is False
    assert outcome.reranking_available is False
    assert outcome.rerank_candidates == 0
    assert all(r.rerank_score is None for r in outcome.results)


def test_empty_candidate_set_never_loads_reranker():
    factory = _CountingRerankerFactory()
    service, _, _ = _service([], [], reranking_enabled=True, reranker_factory=factory)

    outcome = service.search("nothing matches", top_k=10)

    assert factory.call_count == 0
    assert outcome.results == []
    # Both retrievers "succeed" (no exception) but return nothing — RRF
    # fuses two empty lists into an empty pool; the strategy still
    # reflects that both were available, just with 0 candidates.
    assert outcome.strategy == "hybrid_rrf"
    assert outcome.rerank_candidates == 0


def test_one_candidate_may_skip_reranking_without_loading_model():
    factory = _CountingRerankerFactory()
    dense = [_result("only", "leave policy", score=0.9)]

    service, _, _ = _service(dense, [], reranking_enabled=True, reranker_factory=factory)
    outcome = service.search("leave policy", top_k=10)

    assert factory.call_count == 0  # single candidate: model never loaded
    assert len(outcome.results) == 1
    assert outcome.reranking_available is True  # available, just not exercised
    assert outcome.strategy == "hybrid_rrf"  # unchanged — no actual reranking happened


def test_reranker_load_failure_raises_a_dedicated_error():
    dense = [_result("a", "leave policy", score=0.9), _result("b", "expense policy", score=0.8)]

    service, _, _ = _service(dense, [], reranking_enabled=True, reranker_factory=_AlwaysFailsRerankerFactory())

    with pytest.raises(RerankerModelLoadError):
        service.search("leave policy", top_k=10)


def test_final_results_limited_to_requested_top_k():
    factory = _CountingRerankerFactory()
    dense = [_result(f"d{i}", f"candidate {i} leave policy", score=1.0 - i * 0.01) for i in range(10)]

    service, _, _ = _service(dense, [], reranking_enabled=True, reranker_factory=factory, rerank_candidate_k=10)
    outcome = service.search("leave policy", top_k=3)

    assert len(outcome.results) == 3


def test_results_follow_reranker_ordering_not_rrf_ordering():
    # FakeReranker scores by query-word overlap — construct a case where
    # the RRF order and the (fake) rerank order clearly disagree.
    factory = _CountingRerankerFactory()
    dense = [
        _result("rrf_first_but_irrelevant", "completely unrelated filler text", score=0.99),
        _result("rrf_second_but_relevant", "leave policy leave policy leave", score=0.50),
    ]

    service, _, _ = _service(dense, [], reranking_enabled=True, reranker_factory=factory)
    outcome = service.search("leave policy", top_k=10)

    assert outcome.results[0].chunk_id == "rrf_second_but_relevant"


def test_reranking_metadata_is_accurate_when_disabled():
    factory = _CountingRerankerFactory()
    dense = [_result("a", "leave policy", score=0.9)]

    service, _, _ = _service(dense, [], reranking_enabled=False, reranker_factory=factory)
    outcome = service.search("leave policy", top_k=10)

    assert outcome.reranking_enabled is False
    assert outcome.reranking_available is False
    assert outcome.strategy == "hybrid_rrf"


def test_reranking_metadata_is_accurate_when_enabled_and_successful():
    factory = _CountingRerankerFactory()
    dense = [_result("a", "leave policy", score=0.9), _result("b", "expense policy", score=0.8)]

    service, _, _ = _service(dense, [], reranking_enabled=True, reranker_factory=factory)
    outcome = service.search("leave policy", top_k=10)

    assert outcome.reranking_enabled is True
    assert outcome.reranking_available is True
    assert outcome.strategy == "hybrid_rrf_reranked"


def test_rerank_candidate_pool_uses_rerank_candidate_k_not_top_k():
    factory = _CountingRerankerFactory()
    dense = [_result(f"d{i}", f"candidate {i} leave", score=1.0 - i * 0.01) for i in range(15)]

    service, _, _ = _service(dense, [], reranking_enabled=True, reranker_factory=factory, rerank_candidate_k=5)
    outcome = service.search("leave", top_k=3)

    # pool sent to the reranker is capped at rerank_candidate_k (5), even
    # though 15 dense candidates and top_k=3 are both different numbers.
    assert outcome.rerank_candidates == 5
