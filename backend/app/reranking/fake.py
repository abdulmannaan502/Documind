"""Deterministic fake Reranker for tests — no model download, no torch.

Scores each candidate by how many of the query's words appear in its
text (case-insensitive) — crude, but genuinely query-dependent and
deterministic, so tests can assert real reordering behavior rather than
a fixed/no-op ranking.
"""
from dataclasses import replace

from app.retrieval.result import RetrievalResult


class FakeReranker:
    def __init__(self, model_name: str = "fake-reranker-model") -> None:
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        return self._model_name

    def rerank(self, query: str, candidates: list[RetrievalResult]) -> list[RetrievalResult]:
        if not candidates:
            return []

        query_words = set(query.lower().split())
        rescored = []
        for candidate in candidates:
            candidate_words = set(candidate.text.lower().split())
            score = float(len(query_words & candidate_words))
            rescored.append(
                replace(candidate, score=score, rerank_score=score, retrieval_method="hybrid_reranked")
            )

        rescored.sort(key=lambda r: (-r.score, r.chunk_id))
        return rescored
