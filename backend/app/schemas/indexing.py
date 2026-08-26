"""Pydantic response DTOs for the indexing API. Never exposes raw vectors."""
import uuid

from pydantic import BaseModel

from app.indexing.service import IndexResult, IndexStatus


class IndexResponse(BaseModel):
    document_id: uuid.UUID
    status: str
    indexed_chunks: int
    failed_chunks: int
    embedding_model: str

    @classmethod
    def from_result(cls, result: IndexResult) -> "IndexResponse":
        return cls(
            document_id=result.document_id,
            status=result.status,
            indexed_chunks=result.indexed_chunks,
            failed_chunks=result.failed_chunks,
            embedding_model=result.embedding_model,
        )


class IndexStatusResponse(BaseModel):
    total_chunks: int
    pending: int
    indexing: int
    indexed: int
    failed: int
    embedding_model: str

    @classmethod
    def from_status(cls, status: IndexStatus) -> "IndexStatusResponse":
        return cls(
            total_chunks=status.total_chunks,
            pending=status.pending,
            indexing=status.indexing,
            indexed=status.indexed,
            failed=status.failed,
            embedding_model=status.embedding_model,
        )
