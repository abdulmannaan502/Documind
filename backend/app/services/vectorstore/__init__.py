"""Vector persistence/search infrastructure abstraction.

Knows nothing about embedding models — it only deals in already-computed
vectors, opaque point IDs, and payload dicts.
"""
from app.services.vectorstore.base import VectorPoint, VectorStore

__all__ = ["VectorPoint", "VectorStore"]
