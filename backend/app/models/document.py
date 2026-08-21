"""Document ingestion models: Document, DocumentPage, DocumentChunk.

Relationships
-------------
Document 1--* DocumentPage 1--* DocumentChunk
Document 1------------------* DocumentChunk   (direct FK, always set)

A chunk always points straight at its document (for cheap "which
document" lookups) and, when the source format has one, at the page it
came from. Deleting a Document cascades to its pages and chunks at the
database level (ON DELETE CASCADE) so nothing is ever orphaned.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class DocumentStatus(str, enum.Enum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class EmbeddingStatus(str, enum.Enum):
    PENDING = "PENDING"
    INDEXING = "INDEXING"
    INDEXED = "INDEXED"
    FAILED = "FAILED"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_checksum", "checksum"),
        Index("ix_documents_status", "status"),
        Index("ix_documents_owner_id", "owner_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Nullable at the schema level only to accommodate documents that
    # existed before Phase 8 introduced ownership (see the Phase 8
    # migration's docstring) — every new upload always sets this from
    # the authenticated caller (app/ingestion/service.py), never from
    # request input. A NULL owner_id is permanently inaccessible through
    # any owner-scoped API, by design (no silent reassignment).
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )

    # Internal, generated storage key — never derived from user input.
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    # As uploaded, sanitized to a bare display name (not a filesystem path).
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(127), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus, name="document_status"),
        nullable=False,
        default=DocumentStatus.UPLOADED,
    )
    # Set only when status == FAILED. Sanitized (no stack traces).
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    pages: Mapped[list["DocumentPage"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (
        # Leading column (document_id) also serves plain "pages for this
        # document" lookups, so a separate single-column index would be
        # redundant on top of this one.
        UniqueConstraint("document_id", "page_number", name="uq_document_pages_document_id_page_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    # 1-based. For formats without a real page concept (TXT/Markdown/DOCX)
    # the whole document is a single logical page (page_number=1) rather
    # than fabricated page boundaries.
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped["Document"] = relationship(back_populates="pages")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="page", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        # (document_id, chunk_index) as a unique composite index serves the
        # "document_id" and "chunk_index" lookup patterns in one index and
        # enforces no duplicate positions within a document — a single
        # standalone chunk_index index (with no document_id) wouldn't be
        # useful on its own, since chunk_index is only ever meaningful
        # relative to a document.
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_document_id_chunk_index"),
        Index("ix_document_chunks_page_id", "page_id"),
        Index("ix_document_chunks_embedding_status", "embedding_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_pages.id", ondelete="CASCADE"), nullable=True
    )
    # 0-based, unique per document — the chunk's position in the overall
    # document (not per-page), so ordering survives independent of paging.
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    character_count: Mapped[int] = mapped_column(Integer, nullable=False)
    # Left null until a tokenizer is introduced alongside embeddings.
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # document_id / page_number / section / chunk_index, duplicated here
    # (alongside the columns above) so this row is a self-contained
    # payload once it's mirrored into the future vector store.
    chunk_metadata: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)

    # --- Vector indexing state (Phase 3). The vector itself lives in
    # Qdrant, keyed by this chunk's id — never stored in Postgres. ---
    embedding_status: Mapped[EmbeddingStatus] = mapped_column(
        Enum(EmbeddingStatus, name="embedding_status"),
        nullable=False,
        default=EmbeddingStatus.PENDING,
    )
    # The model that produced the chunk's current vector — lets a future
    # phase detect vectors that are stale relative to EMBEDDING_MODEL.
    embedding_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set only when embedding_status == FAILED. Sanitized (no stack traces).
    embedding_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- Lexical search (Phase 4) ---
    # document_chunks.search_vector exists in the actual database (added
    # by the Alembic migration as a native PostgreSQL
    # GENERATED ALWAYS AS (to_tsvector(...)) STORED column, GIN-indexed)
    # but is deliberately *not* mapped here as an ORM column. Two reasons:
    #   1. TSVECTOR/to_tsvector have no SQLite equivalent, so mapping it
    #      would break Base.metadata.create_all() for every table on the
    #      in-memory SQLite engine the fast unit/API test tier uses — not
    #      just this one.
    #   2. Generated columns reject explicit writes. A mapped column with
    #      no Python-side value is still included by SQLAlchemy's batched
    #      INSERT (as an explicit NULL) once more than one row is flushed
    #      in the same statement, which Postgres then rejects outright:
    #      "cannot insert a non-DEFAULT value into column search_vector".
    #      Not mapping it sidesteps this rather than fighting the ORM.
    # app.retrieval.lexical.LexicalRetriever reads it via a raw
    # sqlalchemy.column("search_vector") expression instead — it only
    # ever needs it inside a WHERE/ORDER BY, never as a Python value.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped["Document"] = relationship(back_populates="chunks")
    page: Mapped["DocumentPage | None"] = relationship(back_populates="chunks")
