"""File storage abstraction — knows nothing about SQLAlchemy or FastAPI."""
from app.services.storage.base import DocumentStorage
from app.services.storage.local import LocalDocumentStorage

__all__ = ["DocumentStorage", "LocalDocumentStorage"]
