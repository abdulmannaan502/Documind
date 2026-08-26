"""Domain exceptions for the embedding layer."""


class EmbeddingError(Exception):
    """Base class for all embedding-provider errors."""


class EmbeddingModelLoadError(EmbeddingError):
    """The configured embedding model could not be loaded. Never falls back silently."""
