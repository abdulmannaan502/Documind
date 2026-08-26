"""Unit tests for the reranker layer.

FakeReranker only — no model download. See test_reranker_real.py (marked
`model`) for the real cross-encoder, and test_retrieval_service_reranking.py
for how RetrievalService decides when to invoke a reranker at all.
"""
from dataclasses import replace

from app.reranking.fake import FakeReranker
from app.retrieval.result import RetrievalResult


def _result(chunk_id: str, text: str, score: float = 0.5) -> RetrievalResult:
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
        retrieval_method="hybrid",
        rrf_score=score,
    )


def test_deterministic_for_the_same_input():
    reranker = FakeReranker()
    candidates = [_result("a", "the leave policy allows twenty days"), _result("b", "firewall rules")]

    first = [(r.chunk_id, r.score) for r in reranker.rerank("leave policy", candidates)]
    second = [(r.chunk_id, r.score) for r in reranker.rerank("leave policy", candidates)]
    assert first == second


def test_candidates_are_reordered_by_relevance():
    reranker = FakeReranker()
    candidates = [
        _result("irrelevant", "quantum thermodynamics turbine spacecraft"),
        _result("relevant", "leave policy grants twenty days of leave"),
    ]

    reranked = reranker.rerank("leave policy", candidates)

    assert [r.chunk_id for r in reranked] == ["relevant", "irrelevant"]


def test_score_is_preserved_as_rerank_score_and_score():
    reranker = FakeReranker()
    candidates = [_result("a", "leave policy leave policy")]

    reranked = reranker.rerank("leave policy", candidates)

    assert reranked[0].rerank_score is not None
    assert reranked[0].score == reranked[0].rerank_score
    assert reranked[0].retrieval_method == "hybrid_reranked"


def test_earlier_stage_scores_are_not_lost():
    reranker = FakeReranker()
    candidate = replace(_result("a", "leave policy", score=0.033), rrf_score=0.033, dense_score=0.8)

    reranked = reranker.rerank("leave policy", [candidate])

    assert reranked[0].rrf_score == 0.033
    assert reranked[0].dense_score == 0.8


def test_empty_candidate_list_returns_empty_list():
    reranker = FakeReranker()
    assert reranker.rerank("query", []) == []


def test_one_candidate():
    reranker = FakeReranker()
    candidates = [_result("only", "leave policy text")]
    reranked = reranker.rerank("leave policy", candidates)
    assert len(reranked) == 1
    assert reranked[0].chunk_id == "only"


def test_multiple_candidates_all_returned():
    reranker = FakeReranker()
    candidates = [_result(f"c{i}", f"candidate text number {i}") for i in range(10)]
    reranked = reranker.rerank("candidate", candidates)
    assert len(reranked) == 10
    assert {r.chunk_id for r in reranked} == {c.chunk_id for c in candidates}


def test_tied_scores_break_ties_deterministically_by_chunk_id():
    reranker = FakeReranker()
    candidates = [_result("zzz", "no overlap here"), _result("aaa", "also no overlap here")]
    reranked = reranker.rerank("nonmatching query words", candidates)
    # both score 0 (no query-word overlap) -> chunk_id tiebreak
    assert reranked[0].score == reranked[1].score
    assert [r.chunk_id for r in reranked] == ["aaa", "zzz"]


def test_model_name_is_exposed():
    reranker = FakeReranker(model_name="custom-fake")
    assert reranker.model_name == "custom-fake"
