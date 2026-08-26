"""Domain exceptions for the reranking layer."""


class RerankingError(Exception):
    """Base class for all reranking errors."""


class RerankerModelLoadError(RerankingError):
    """The configured reranker model could not be loaded. Never falls back to RRF silently."""
