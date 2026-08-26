"""FastAPI dependency that provides the configured VectorStore."""
from functools import lru_cache

from app.core.config import get_settings
from app.services.vectorstore.base import VectorStore
from app.services.vectorstore.qdrant import QdrantVectorStore


@lru_cache
def get_vector_store() -> VectorStore:
    settings = get_settings()
    return QdrantVectorStore(settings.QDRANT_URL, settings.QDRANT_COLLECTION, api_key=settings.QDRANT_API_KEY)
