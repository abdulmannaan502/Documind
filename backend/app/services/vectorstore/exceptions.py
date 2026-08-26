"""Domain exceptions for the vector store layer."""


class VectorStoreError(Exception):
    """Base class for all vector-store errors."""


class VectorStoreUnavailableError(VectorStoreError):
    """Qdrant could not be reached. Never silently skipped — always surfaced."""
