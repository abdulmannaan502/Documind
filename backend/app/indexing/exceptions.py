"""Domain exceptions for the indexing service."""


class IndexingError(Exception):
    """Base class for all indexing errors."""


class DocumentNotIndexableError(IndexingError):
    """The document exists but isn't in a state that can be indexed (ingestion not COMPLETED)."""
