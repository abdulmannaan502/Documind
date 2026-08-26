"""Domain exceptions for the retrieval layer.

Dense retrieval reuses app.services.vectorstore.exceptions.VectorStoreUnavailableError
directly (it's already a clean domain exception) rather than duplicating it.
"""


class RetrievalError(Exception):
    """Base class for all retrieval errors."""


class LexicalRetrieverUnavailableError(RetrievalError):
    """PostgreSQL full-text search could not be reached/executed. Never silently swallowed."""


class DenseRetrieverUnavailableError(RetrievalError):
    """Dense retrieval's PostgreSQL metadata-resolution step failed.

    Distinct from VectorStoreUnavailableError (Qdrant itself down):
    DenseRetriever gets vector hits from Qdrant but still needs
    PostgreSQL to resolve chunk_id -> text/metadata (see Phase 3 — chunk
    text is deliberately not duplicated in Qdrant), so PostgreSQL being
    down breaks dense retrieval too, just at a different step.
    """


class EmptyQueryError(RetrievalError):
    """The query was empty or whitespace-only."""
