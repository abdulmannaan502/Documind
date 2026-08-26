"""FastAPI dependency that provides the configured EmbeddingProvider.

Cached with lru_cache so the (relatively expensive) model load happens
once per process, the first time indexing is actually requested — never
at import time, so merely collecting tests never touches torch or
Hugging Face.
"""
from functools import lru_cache

from app.core.config import get_settings
from app.embedding.base import EmbeddingProvider
from app.embedding.sentence_transformer_provider import SentenceTransformerEmbeddingProvider


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    return SentenceTransformerEmbeddingProvider(
        settings.EMBEDDING_MODEL,
        device=settings.EMBEDDING_DEVICE,
        normalize=settings.EMBEDDING_NORMALIZE,
        batch_size=settings.EMBEDDING_BATCH_SIZE,
    )
