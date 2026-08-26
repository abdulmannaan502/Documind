"""Ingestion service: orchestrates upload, parsing, chunking, and persistence.

This is the one place that talks to the database (via the SQLAlchemy
session it's given), the storage service, and the parser/chunker layers.
The API layer calls into this and nothing else — it must not parse or
chunk anything itself.
"""
import logging
import time

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ingestion.checksum import compute_checksum
from app.ingestion.chunking.chunker import RecursiveChunker
from app.ingestion.exceptions import DocumentNotFoundError
from app.ingestion.parsers.factory import get_parser
from app.ingestion.validation import sanitize_filename, validate_upload
from app.models.document import Document, DocumentChunk, DocumentPage, DocumentStatus
from app.services.storage.base import DocumentStorage

logger = logging.getLogger(__name__)


class IngestionService:
    def __init__(self, db: Session, storage: DocumentStorage) -> None:
        self.db = db
        self.storage = storage
        settings = get_settings()
        self._max_upload_size_bytes = settings.max_upload_size_bytes
        self._chunker = RecursiveChunker(chunk_size=settings.CHUNK_SIZE, chunk_overlap=settings.CHUNK_OVERLAP)

    # --- Upload -----------------------------------------------------

    def upload_document(
        self, *, original_filename: str, content_type: str, content: bytes, owner_id
    ) -> tuple[Document, bool]:
        """Validate, store, and ingest an uploaded file, owned by owner_id.

        Returns (document, is_duplicate). When a document with the same
        checksum already exists *for this owner*, no new record or file is
        created — the existing one is returned with is_duplicate=True.
        Checksum dedup is deliberately scoped per-owner (not global):
        matching another user's checksum must never hand back their
        document — that would leak its existence and content across the
        ownership boundary.
        """
        extension = validate_upload(
            original_filename=original_filename,
            content_type=content_type,
            size_bytes=len(content),
            max_size_bytes=self._max_upload_size_bytes,
        )

        checksum = compute_checksum(content)

        existing = (
            self.db.query(Document)
            .filter(Document.checksum == checksum, Document.owner_id == owner_id)
            .first()
        )
        if existing is not None:
            return existing, True

        storage_key = self.storage.save(content, extension=extension)

        document = Document(
            filename=storage_key,
            original_filename=sanitize_filename(original_filename),
            content_type=content_type or "application/octet-stream",
            file_size=len(content),
            checksum=checksum,
            status=DocumentStatus.UPLOADED,
            owner_id=owner_id,
        )
        self.db.add(document)
        try:
            self.db.commit()
        except IntegrityError:
            # Lost a race against a concurrent upload of the same file by
            # the same owner.
            self.db.rollback()
            self.storage.delete(storage_key)
            existing = (
                self.db.query(Document)
                .filter(Document.checksum == checksum, Document.owner_id == owner_id)
                .first()
            )
            if existing is not None:
                return existing, True
            raise
        self.db.refresh(document)

        self._process(document, content, extension)
        return document, False

    # --- Processing ---------------------------------------------------

    def _process(self, document: Document, content: bytes, extension: str) -> None:
        document.status = DocumentStatus.PROCESSING
        self.db.commit()
        start = time.perf_counter()

        try:
            parser = get_parser(extension)
            parsed = parser.parse(content)

            pages_by_number: dict[int, DocumentPage] = {}
            for page_number in sorted({block.page_number for block in parsed.blocks}):
                page_text = "\n\n".join(
                    block.text for block in parsed.blocks if block.page_number == page_number and block.text.strip()
                )
                page = DocumentPage(document_id=document.id, page_number=page_number, text=page_text)
                self.db.add(page)
                pages_by_number[page_number] = page
            self.db.flush()

            chunks = self._chunker.chunk_blocks(parsed.blocks)
            for chunk in chunks:
                page = pages_by_number.get(chunk.page_number)
                self.db.add(
                    DocumentChunk(
                        document_id=document.id,
                        page_id=page.id if page else None,
                        chunk_index=chunk.chunk_index,
                        text=chunk.text,
                        character_count=len(chunk.text),
                        token_count=None,
                        chunk_metadata={
                            "document_id": str(document.id),
                            "document_name": document.original_filename,
                            "page_number": chunk.page_number,
                            "section": chunk.section,
                            "chunk_index": chunk.chunk_index,
                        },
                    )
                )

            document.status = DocumentStatus.COMPLETED
            document.error_message = None
            self.db.commit()
            logger.info(
                "ingestion completed document_id=%s extension=%s page_count=%d chunk_count=%d duration_ms=%.1f",
                document.id,
                extension,
                len(pages_by_number),
                len(chunks),
                (time.perf_counter() - start) * 1000,
            )
        except Exception as exc:  # noqa: BLE001 - deliberately broad: any parse/chunk failure marks the doc FAILED
            self.db.rollback()
            logger.exception("Ingestion failed for document %s", document.id)
            document.status = DocumentStatus.FAILED
            document.error_message = f"{type(exc).__name__}: {exc}"[:500]
            self.db.commit()
            logger.warning(
                "ingestion failed document_id=%s extension=%s error_type=%s duration_ms=%.1f",
                document.id,
                extension,
                type(exc).__name__,
                (time.perf_counter() - start) * 1000,
            )

    # --- Retrieval / deletion -----------------------------------------

    def list_documents(self, *, limit: int, offset: int, owner_id) -> tuple[list[Document], int]:
        total = self.db.query(func.count(Document.id)).filter(Document.owner_id == owner_id).scalar() or 0
        items = (
            self.db.query(Document)
            .filter(Document.owner_id == owner_id)
            .order_by(Document.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return items, total

    def get_document(self, document_id, owner_id) -> Document:
        """Raises DocumentNotFoundError both when the id doesn't exist at
        all *and* when it belongs to another owner — the two cases are
        indistinguishable to the caller by design (see the Phase 8 report's
        404-vs-403 policy: existence of another user's document is never
        revealed). The ownership check is a query predicate, not a
        fetch-then-compare, so an unauthorized row is never even loaded."""
        document = (
            self.db.query(Document)
            .filter(Document.id == document_id, Document.owner_id == owner_id)
            .first()
        )
        if document is None:
            raise DocumentNotFoundError(f"Document {document_id} not found")
        return document

    def count_pages(self, document_id) -> int:
        return self.db.query(func.count(DocumentPage.id)).filter(DocumentPage.document_id == document_id).scalar() or 0

    def count_chunks(self, document_id) -> int:
        return (
            self.db.query(func.count(DocumentChunk.id)).filter(DocumentChunk.document_id == document_id).scalar()
            or 0
        )

    def delete_document(self, document_id, owner_id) -> None:
        document = self.get_document(document_id, owner_id)
        storage_key = document.filename
        self.db.delete(document)
        self.db.commit()
        self.storage.delete(storage_key)
