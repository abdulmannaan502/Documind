"""Reranker interface.

Deliberately narrow: one method, one identity property. A reranker
receives a query and a list of already-resolved candidates (text
included) and returns them reordered — it has no knowledge of Qdrant,
no knowledge of SQLAlchemy, and performs no database queries of its own.
"""
from typing import Protocol

from app.retrieval.result import RetrievalResult


class Reranker(Protocol):
    @property
    def model_name(self) -> str:
        """Identifier for the reranking model in use."""

    def rerank(self, query: str, candidates: list[RetrievalResult]) -> list[RetrievalResult]:
        """Score and reorder candidates against the query, best match first.

        Returns every candidate passed in (never drops any) — trimming to
        a final top_k is the caller's (RetrievalService's) job.
        """
