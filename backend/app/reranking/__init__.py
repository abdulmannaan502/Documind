"""Cross-encoder reranking.

Sits after RRFFusion in the retrieval pipeline: RetrievalService hands
the reranker a query and already-resolved candidate RetrievalResults
(text included) — the reranker never queries Qdrant or PostgreSQL
itself, and never sees anything internal to either.
"""
from app.reranking.base import Reranker

__all__ = ["Reranker"]
