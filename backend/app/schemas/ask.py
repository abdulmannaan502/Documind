"""Pydantic request/response DTOs for the /ask (RAG answer) API.

Never exposes: raw embeddings, Qdrant internals, database connection
details, API keys, the system prompt, or raw provider exceptions.
"""
import uuid

from pydantic import BaseModel, Field, field_validator

from app.generation.service import AskOutcome
from app.schemas.search import RetrievalMetadata


class AskRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1)

    @field_validator("query")
    @classmethod
    def _query_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


class CitationItem(BaseModel):
    citation_id: str
    document_id: uuid.UUID
    document_name: str
    page_number: int | None
    section: str | None


class GenerationMetadata(BaseModel):
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: float | None = None


class AskResponse(BaseModel):
    query: str
    answer: str
    citations: list[CitationItem]
    retrieval: RetrievalMetadata
    # Null only when no LLM call happened at all (empty context — see
    # generation.service.RAGService.ask's NO_CONTEXT_ANSWER path).
    generation: GenerationMetadata | None

    @classmethod
    def from_outcome(cls, outcome: AskOutcome) -> "AskResponse":
        citations = [
            CitationItem(
                citation_id=entry.citation_id,
                document_id=uuid.UUID(entry.document_id),
                document_name=entry.document_name,
                page_number=entry.page_number,
                section=entry.section,
            )
            for entry in outcome.context.entries
        ]

        generation = None
        if outcome.generation is not None:
            generation = GenerationMetadata(
                model=outcome.generation.model_name,
                input_tokens=outcome.generation.input_tokens,
                output_tokens=outcome.generation.output_tokens,
                total_tokens=outcome.generation.total_tokens,
                latency_ms=outcome.generation.latency_ms,
            )

        so = outcome.search_outcome
        retrieval = RetrievalMetadata(
            strategy=so.strategy,
            dense_available=so.dense_available,
            lexical_available=so.lexical_available,
            reranking_enabled=so.reranking_enabled,
            reranking_available=so.reranking_available,
            dense_candidates=so.dense_candidates,
            lexical_candidates=so.lexical_candidates,
            rerank_candidates=so.rerank_candidates,
        )

        return cls(
            query=outcome.query,
            answer=outcome.answer,
            citations=citations,
            retrieval=retrieval,
            generation=generation,
        )
