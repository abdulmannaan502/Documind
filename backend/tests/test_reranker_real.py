"""Tests against the real, configured reranker model.

Downloads/loads BAAI/bge-reranker-base (or whatever RERANKER_MODEL is
set to) via sentence-transformers/torch — slow and network-dependent, so
these are excluded from the default test run (see pytest.ini) and must
be run explicitly:

    pytest -m model
"""
import math

import pytest

pytestmark = pytest.mark.model


@pytest.fixture(scope="module")
def reranker():
    from app.reranking.cross_encoder import CrossEncoderReranker

    return CrossEncoderReranker("BAAI/bge-reranker-base", device="cpu")


def _result(chunk_id: str, text: str):
    from app.retrieval.result import RetrievalResult

    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        document_name="doc.txt",
        page_id=None,
        page_number=1,
        section=None,
        chunk_index=0,
        text=text,
        score=0.5,
        retrieval_method="hybrid",
    )


def test_model_loads(reranker):
    assert reranker is not None


def test_model_name(reranker):
    assert reranker.model_name == "BAAI/bge-reranker-base"


def test_score_count_matches_candidate_count(reranker):
    candidates = [
        _result("a", "Employees receive twenty days of paid leave per year."),
        _result("b", "The office firewall blocks unauthorized connections."),
        _result("c", "Reimbursement requests must be submitted within thirty days."),
    ]
    reranked = reranker.rerank("What is the leave policy?", candidates)
    assert len(reranked) == len(candidates)
    assert {r.chunk_id for r in reranked} == {c.chunk_id for c in candidates}


def test_scores_are_finite(reranker):
    candidates = [
        _result("a", "Employees receive twenty days of paid leave per year."),
        _result("b", "The office firewall blocks unauthorized connections."),
    ]
    reranked = reranker.rerank("leave policy", candidates)
    for r in reranked:
        assert math.isfinite(r.rerank_score)


def test_relevant_candidate_ranks_above_irrelevant_one(reranker):
    candidates = [
        _result("irrelevant", "The office firewall blocks unauthorized inbound network connections."),
        _result("relevant", "Employees receive twenty days of paid annual leave per calendar year."),
    ]
    reranked = reranker.rerank("What is the company's leave policy?", candidates)
    assert reranked[0].chunk_id == "relevant"


def test_deterministic_ordering_for_the_same_input(reranker):
    candidates = [
        _result("a", "Employees receive twenty days of paid leave per year."),
        _result("b", "The office firewall blocks unauthorized connections."),
        _result("c", "Reimbursement requests must be submitted within thirty days."),
    ]
    first = [r.chunk_id for r in reranker.rerank("leave policy", candidates)]
    second = [r.chunk_id for r in reranker.rerank("leave policy", candidates)]
    assert first == second


def test_batch_inference_works_for_more_candidates_than_batch_size(reranker):
    # RERANKER_BATCH_SIZE default is 16 — use more candidates than that
    # to exercise the batching path in CrossEncoder.predict().
    candidates = [_result(f"c{i}", f"candidate document number {i} about various topics") for i in range(25)]
    reranked = reranker.rerank("various topics", candidates)
    assert len(reranked) == 25


def test_bad_model_name_raises_a_clear_error_no_silent_fallback():
    from app.reranking.cross_encoder import CrossEncoderReranker
    from app.reranking.exceptions import RerankerModelLoadError

    with pytest.raises(RerankerModelLoadError):
        CrossEncoderReranker("this-model-definitely-does-not-exist/xyz")
