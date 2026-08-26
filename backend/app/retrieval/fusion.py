"""Reciprocal Rank Fusion.

Why RRF instead of summing raw scores
--------------------------------------
Dense cosine similarity (roughly 0-1, clustered near the top of that
range for a normalized-embedding model like BGE) and PostgreSQL's
ts_rank (an unbounded, corpus- and query-dependent lexical weight) are
not the same unit — one retriever's 0.8 does not mean the same thing as
the other's 0.8. Adding them directly would let whichever retriever
happens to produce numerically larger scores dominate the fusion,
regardless of actual relevance. RRF sidesteps this entirely by only ever
looking at *rank position* within each retriever's own results, never
the raw score magnitude — so the two scoring systems never need to be
put on a common scale.

Formula: RRF(d) = sum(1 / (k + rank_r(d))) over each retriever r that
returned d, where rank_r(d) is d's 1-based rank in retriever r's results
and k is RRF_K (default 60, the constant from the original RRF paper —
it de-emphasizes the exact top rank so a single retriever's #1 result
doesn't automatically dominate over a document both retrievers agree on).
"""
from dataclasses import replace

from app.retrieval.result import RetrievalResult


class RRFFusion:
    def __init__(self, k: int = 60) -> None:
        self.k = k

    def fuse(
        self, dense_results: list[RetrievalResult], lexical_results: list[RetrievalResult], *, top_k: int
    ) -> list[RetrievalResult]:
        combined: dict[str, RetrievalResult] = {}

        for rank, result in enumerate(dense_results, start=1):
            contribution = 1.0 / (self.k + rank)
            existing = combined.get(result.chunk_id)
            if existing is None:
                combined[result.chunk_id] = replace(
                    result,
                    retrieval_method="hybrid",
                    score=contribution,
                    dense_rank=rank,
                    dense_score=result.score,
                )
            else:
                combined[result.chunk_id] = replace(
                    existing,
                    score=existing.score + contribution,
                    dense_rank=rank,
                    dense_score=result.score,
                )

        for rank, result in enumerate(lexical_results, start=1):
            contribution = 1.0 / (self.k + rank)
            existing = combined.get(result.chunk_id)
            if existing is None:
                combined[result.chunk_id] = replace(
                    result,
                    retrieval_method="hybrid",
                    score=contribution,
                    lexical_rank=rank,
                    lexical_score=result.score,
                )
            else:
                combined[result.chunk_id] = replace(
                    existing,
                    score=existing.score + contribution,
                    lexical_rank=rank,
                    lexical_score=result.score,
                )

        # rrf_score is set once contributions from both retrievers have
        # finished accumulating into `score` above — kept alongside
        # `score` (rather than only in it) so a later reranking stage can
        # overwrite `score` with a cross-encoder score without losing
        # this fused value.
        combined = {chunk_id: replace(result, rrf_score=result.score) for chunk_id, result in combined.items()}

        # Deterministic ordering: RRF score descending, chunk_id as a
        # stable tiebreaker for exact score ties (e.g. two chunks that
        # each appear in only one retriever, at the same rank).
        ranked = sorted(combined.values(), key=lambda r: (-r.score, r.chunk_id))
        return ranked[:top_k]
