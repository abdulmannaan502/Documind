"""Grounded answer generation.

Sits after retrieval + reranking in the pipeline: RAGService hands the
generation provider a fully-built prompt (system + user) and gets back
plain generated text — the provider itself knows nothing about FastAPI,
Qdrant, SQLAlchemy, or how the context it was given was retrieved.
"""
from app.generation.base import GenerationProvider, GenerationResult

__all__ = ["GenerationProvider", "GenerationResult"]
