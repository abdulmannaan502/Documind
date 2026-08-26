"""Pydantic request/response DTOs for the search API. Never exposes raw
vectors, internal Qdrant/SQLAlchemy objects, or reranker model internals."""
import uuid

from pydantic import BaseModel, Field, field_validator

from app.retrieval.result import RetrievalResult
from app.retrieval.service import SearchOutcome


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1)

    @field_validator("query")
    @classmethod
    def _query_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


class SearchResultItem(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_id: uuid.UUID | None
    page_number: int | None
    section: str | None
    chunk_index: int
    text: str
    score: float
    retrieval_method: str
    metadata: dict = {}
    dense_rank: int | None = None
    lexical_rank: int | None = None
    dense_score: float | None = None
    lexical_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None

    @classmethod
    def from_result(cls, result: RetrievalResult) -> "SearchResultItem":
        return cls(
            chunk_id=uuid.UUID(result.chunk_id),
            document_id=uuid.UUID(result.document_id),
            document_name=result.document_name,
            page_id=uuid.UUID(result.page_id) if result.page_id else None,
            page_number=result.page_number,
            section=result.section,
            chunk_index=result.chunk_index,
            text=result.text,
            score=result.score,
            retrieval_method=result.retrieval_method,
            metadata=result.metadata,
            dense_rank=result.dense_rank,
            lexical_rank=result.lexical_rank,
            dense_score=result.dense_score,
            lexical_score=result.lexical_score,
            rrf_score=result.rrf_score,
            rerank_score=result.rerank_score,
        )


class RetrievalMetadata(BaseModel):
    strategy: str
    dense_available: bool
    lexical_available: bool
    reranking_enabled: bool
    reranking_available: bool
    dense_candidates: int
    lexical_candidates: int
    rerank_candidates: int


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResultItem]
    retrieval: RetrievalMetadata

    @classmethod
    def from_outcome(cls, outcome: SearchOutcome) -> "SearchResponse":
        return cls(
            query=outcome.query,
            results=[SearchResultItem.from_result(r) for r in outcome.results],
            retrieval=RetrievalMetadata(
                strategy=outcome.strategy,
                dense_available=outcome.dense_available,
                lexical_available=outcome.lexical_available,
                reranking_enabled=outcome.reranking_enabled,
                reranking_available=outcome.reranking_available,
                dense_candidates=outcome.dense_candidates,
                lexical_candidates=outcome.lexical_candidates,
                rerank_candidates=outcome.rerank_candidates,
            ),
        )
