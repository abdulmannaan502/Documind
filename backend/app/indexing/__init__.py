"""Indexing pipeline: DocumentChunk -> EmbeddingProvider -> VectorStore.

Coordinates the embedding provider and vector store; neither of those two
knows about the other, and neither knows about FastAPI or SQLAlchemy.
"""
