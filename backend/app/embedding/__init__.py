"""Embedding provider abstraction.

Knows nothing about Qdrant or any other vector store — its only job is
turning text into vectors.
"""
from app.embedding.base import EmbeddingProvider

__all__ = ["EmbeddingProvider"]
