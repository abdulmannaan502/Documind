"""FastAPI dependency that provides the configured DocumentStorage."""
from functools import lru_cache

from app.core.config import get_settings
from app.services.storage.base import DocumentStorage
from app.services.storage.local import LocalDocumentStorage


@lru_cache
def get_storage() -> DocumentStorage:
    settings = get_settings()
    return LocalDocumentStorage(settings.DOCUMENT_STORAGE_PATH)
