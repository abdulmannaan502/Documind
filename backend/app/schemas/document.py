"""Pydantic response DTOs for the document ingestion API.

Deliberately metadata-only: no chunk/page text is ever included here, and
the internal storage key (Document.filename) is never serialized — only
the sanitized, user-facing original_filename is exposed, under the JSON
key "filename".
"""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.document import Document, DocumentStatus


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    content_type: str
    file_size: int
    status: DocumentStatus
    checksum: str
    error_message: str | None = None
    page_count: int = 0
    chunk_count: int = 0
    duplicate: bool = False
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(
        cls, document: Document, *, page_count: int = 0, chunk_count: int = 0, duplicate: bool = False
    ) -> "DocumentResponse":
        return cls(
            id=document.id,
            filename=document.original_filename,
            content_type=document.content_type,
            file_size=document.file_size,
            status=document.status,
            checksum=document.checksum,
            error_message=document.error_message,
            page_count=page_count,
            chunk_count=chunk_count,
            duplicate=duplicate,
            created_at=document.created_at,
            updated_at=document.updated_at,
        )


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int
