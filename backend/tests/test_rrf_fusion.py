"""Extensive unit tests for Reciprocal Rank Fusion."""
from app.retrieval.fusion import RRFFusion
from app.retrieval.result import RetrievalResult


def _result(chunk_id: str, score: float, method: str = "dense", **kwargs) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        document_name="doc.txt",
        page_id=None,
        page_number=1,
        section=None,
        chunk_index=0,
        text=f"text for {chunk_id}",
        score=score,
        retrieval_method=method,
        **kwargs,
    )


def test_chunk_in_both_retrievers_gets_contributions_from_both():
    dense = [_result("a", 0.9), _result("b", 0.8)]
    lexical = [_result("a", 0.5, method="lexical"), _result("c", 0.4, method="lexical")]

    fusion = RRFFusion(k=60)
    ranked = fusion.fuse(dense, lexical, top_k=10)

    a = next(r for r in ranked if r.chunk_id == "a")
    expected_score = 1 / (60 + 1) + 1 / (60 + 1)  # rank 1 in both
    assert abs(a.score - expected_score) < 1e-9
    assert a.dense_rank == 1
    assert a.lexical_rank == 1
    assert a.dense_score == 0.9
    assert a.lexical_score == 0.5
    assert a.retrieval_method == "hybrid"


def test_chunk_only_in_dense_remains_in_results():
    dense = [_result("only-dense", 0.9)]
    lexical: list[RetrievalResult] = []

    ranked = RRFFusion(k=60).fuse(dense, lexical, top_k=10)

    assert len(ranked) == 1
    assert ranked[0].chunk_id == "only-dense"
    assert ranked[0].dense_rank == 1
    assert ranked[0].lexical_rank is None
    assert ranked[0].lexical_score is None


def test_chunk_only_in_lexical_remains_in_results():
    dense: list[RetrievalResult] = []
    lexical = [_result("only-lexical", 0.7, method="lexical")]

    ranked = RRFFusion(k=60).fuse(dense, lexical, top_k=10)

    assert len(ranked) == 1
    assert ranked[0].chunk_id == "only-lexical"
    assert ranked[0].lexical_rank == 1
    assert ranked[0].dense_rank is None
    assert ranked[0].dense_score is None


def test_rrf_ordering_is_mathematically_correct():
    # dense: a(1), b(2), c(3)   lexical: c(1), b(2), a(3)
    dense = [_result("a", 0.9), _result("b", 0.8), _result("c", 0.7)]
    lexical = [_result("c", 0.9, method="lexical"), _result("b", 0.8, method="lexical"), _result("a", 0.7, method="lexical")]

    k = 60
    ranked = RRFFusion(k=k).fuse(dense, lexical, top_k=10)

    scores = {r.chunk_id: r.score for r in ranked}
    # a: dense rank 1, lexical rank 3 -> 1/61 + 1/63
    # b: dense rank 2, lexical rank 2 -> 1/62 + 1/62
    # c: dense rank 3, lexical rank 1 -> 1/63 + 1/61
    assert abs(scores["a"] - (1 / (k + 1) + 1 / (k + 3))) < 1e-9
    assert abs(scores["b"] - (1 / (k + 2) + 1 / (k + 2))) < 1e-9
    assert abs(scores["c"] - (1 / (k + 3) + 1 / (k + 1))) < 1e-9
    # a and c are symmetric (same combined score). By convexity of 1/x,
    # 1/(k+1) + 1/(k+3) >= 2/(k+2), so a and c actually edge out b here —
    # RRF isn't simply "average rank", and this test exists precisely to
    # verify the fusion follows the real formula rather than assumptions
    # about it.
    assert scores["a"] > scores["b"]
    assert scores["c"] > scores["b"]
    assert abs(scores["a"] - scores["c"]) < 1e-9
    assert ranked[0].chunk_id == "a"  # tied with c; "a" wins the chunk_id tiebreak
    assert ranked[-1].chunk_id == "b"


def test_duplicate_chunk_produces_only_one_final_result():
    dense = [_result("dup", 0.9), _result("dup", 0.9)]  # pathological duplicate input
    lexical = [_result("dup", 0.5, method="lexical")]

    ranked = RRFFusion(k=60).fuse(dense, lexical, top_k=10)

    assert len(ranked) == 1
    assert ranked[0].chunk_id == "dup"


def test_deterministic_ordering_for_the_same_input():
    dense = [_result("a", 0.9), _result("b", 0.85), _result("c", 0.8)]
    lexical = [_result("b", 0.6, method="lexical"), _result("a", 0.5, method="lexical")]

    fusion = RRFFusion(k=60)
    first = [r.chunk_id for r in fusion.fuse(dense, lexical, top_k=10)]
    second = [r.chunk_id for r in fusion.fuse(dense, lexical, top_k=10)]

    assert first == second


def test_tied_scores_break_ties_deterministically_by_chunk_id():
    # Two chunks that appear only in dense, at the same rank position in
    # separate calls, would have identical RRF scores — the tiebreak must
    # still produce a stable order.
    dense = [_result("zzz", 0.9), _result("aaa", 0.9)]
    lexical: list[RetrievalResult] = []

    ranked = RRFFusion(k=60).fuse(dense, lexical, top_k=10)
    # both get rank contributions from their own position (rank 1 and 2
    # respectively) so they aren't actually tied here — construct a real
    # tie instead: two independent fuse() calls, single-item each.
    only_a = RRFFusion(k=60).fuse([_result("aaa", 0.9)], [], top_k=10)
    only_z = RRFFusion(k=60).fuse([_result("zzz", 0.9)], [], top_k=10)
    assert only_a[0].score == only_z[0].score  # both rank 1 in their own list

    # When both are actually tied within one fuse() call (e.g. via
    # separate retrievers each contributing an independent rank-1), the
    # chunk_id tiebreak keeps ordering stable and reproducible.
    tied_dense = [_result("aaa", 0.9)]
    tied_lexical = [_result("zzz", 0.9, method="lexical")]
    tied_ranked = RRFFusion(k=60).fuse(tied_dense, tied_lexical, top_k=10)
    assert tied_ranked[0].score == tied_ranked[1].score
    assert [r.chunk_id for r in tied_ranked] == ["aaa", "zzz"]  # alphabetical tiebreak


def test_empty_results_from_both_retrievers_returns_empty_list():
    assert RRFFusion(k=60).fuse([], [], top_k=10) == []


def test_top_k_limits_final_output():
    dense = [_result(f"d{i}", 1.0 - i * 0.01) for i in range(20)]
    lexical: list[RetrievalResult] = []

    ranked = RRFFusion(k=60).fuse(dense, lexical, top_k=5)

    assert len(ranked) == 5
    assert [r.chunk_id for r in ranked] == [f"d{i}" for i in range(5)]


def test_rrf_k_constant_changes_relative_weighting():
    dense = [_result("a", 0.9), _result("b", 0.8)]
    lexical = [_result("b", 0.9, method="lexical"), _result("a", 0.8, method="lexical")]

    low_k = RRFFusion(k=1).fuse(dense, lexical, top_k=10)
    high_k = RRFFusion(k=1000).fuse(dense, lexical, top_k=10)

    # Both configurations should tie a/b exactly here (symmetric ranks),
    # but the actual score magnitudes must differ with k.
    assert low_k[0].score != high_k[0].score
