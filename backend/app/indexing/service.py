"""Indexing service: embeds a document's chunks and upserts them into the vector store.

This is the only place that coordinates EmbeddingProvider + VectorStore +
the database for indexing. The API layer calls into this and nothing
else — it must not call either library directly.
"""
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.embedding.base import EmbeddingProvider
from app.indexing.exceptions import DocumentNotIndexableError
from app.ingestion.exceptions import DocumentNotFoundError
from app.models.document import Document, DocumentChunk, DocumentStatus, EmbeddingStatus
from app.services.vectorstore.base import VectorPoint, VectorStore
from app.services.vectorstore.exceptions import VectorStoreUnavailableError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexResult:
    document_id: object
    status: str
    indexed_chunks: int
    failed_chunks: int
    embedding_model: str


@dataclass(frozen=True)
class IndexStatus:
    total_chunks: int
    pending: int
    indexing: int
    indexed: int
    failed: int
    embedding_model: str


def _batched(items: list, size: int):
    for start in range(0, len(items), size):
        yield items[start : start + size]


class IndexingService:
    def __init__(self, db: Session, embedding_provider: EmbeddingProvider, vector_store: VectorStore) -> None:
        self.db = db
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store
        self._batch_size = get_settings().EMBEDDING_BATCH_SIZE

    def index_document(self, document_id, owner_id) -> IndexResult:
        start = time.perf_counter()
        document = self._get_document(document_id, owner_id)
        if document.status != DocumentStatus.COMPLETED:
            raise DocumentNotIndexableError(
                f"Document {document_id} is not indexable: ingestion status is {document.status.value}, not COMPLETED"
            )

        chunks = (
            self.db.query(DocumentChunk)
            .filter(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index)
            .all()
        )
        model_name = self.embedding_provider.model_name

        if not chunks:
            return IndexResult(document.id, "no_chunks", 0, 0, model_name)

        # Idempotent — a no-op if the collection already exists with this
        # dimension. Raises VectorStoreUnavailableError immediately (before
        # touching any chunk state) if Qdrant can't be reached at all.
        self.vector_store.create_collection(dimension=self.embedding_provider.dimension)

        indexed = 0
        failed = 0
        for batch in _batched(chunks, self._batch_size):
            for chunk in batch:
                chunk.embedding_status = EmbeddingStatus.INDEXING
            self.db.commit()

            try:
                vectors = self.embedding_provider.embed_texts([c.text for c in batch])
                points = [
                    VectorPoint(id=str(chunk.id), vector=vector, payload=self._build_payload(chunk, document))
                    for chunk, vector in zip(batch, vectors)
                ]
                self.vector_store.upsert(points)
            except VectorStoreUnavailableError as exc:
                self._mark_batch_failed(batch, exc)
                # Qdrant being down affects every remaining batch too —
                # stop here instead of burning CPU embedding batches that
                # can only fail the same way.
                raise
            except Exception as exc:  # noqa: BLE001 - embedding failures are isolated per batch, not fatal
                logger.exception("Embedding failed for a batch of document %s", document.id)
                self._mark_batch_failed(batch, exc)
                failed += len(batch)
                continue

            now = datetime.now(timezone.utc)
            for chunk in batch:
                chunk.embedding_status = EmbeddingStatus.INDEXED
                chunk.embedding_model = model_name
                chunk.indexed_at = now
                chunk.embedding_error = None
            self.db.commit()
            indexed += len(batch)

        status = "completed" if failed == 0 else "partial_failure"
        logger.info(
            "indexing completed document_id=%s status=%s indexed_chunks=%d failed_chunks=%d "
            "embedding_model=%s duration_ms=%.1f",
            document.id,
            status,
            indexed,
            failed,
            model_name,
            (time.perf_counter() - start) * 1000,
        )
        return IndexResult(document.id, status, indexed, failed, model_name)

    def get_index_status(self, document_id, owner_id) -> IndexStatus:
        document = self._get_document(document_id, owner_id)

        rows = (
            self.db.query(DocumentChunk.embedding_status, func.count(DocumentChunk.id))
            .filter(DocumentChunk.document_id == document.id)
            .group_by(DocumentChunk.embedding_status)
            .all()
        )
        counts = {status: 0 for status in EmbeddingStatus}
        for status, count in rows:
            counts[status] = count

        return IndexStatus(
            total_chunks=sum(counts.values()),
            pending=counts[EmbeddingStatus.PENDING],
            indexing=counts[EmbeddingStatus.INDEXING],
            indexed=counts[EmbeddingStatus.INDEXED],
            failed=counts[EmbeddingStatus.FAILED],
            embedding_model=get_settings().EMBEDDING_MODEL,
        )

    def delete_vectors_for_document(self, document_id) -> None:
        """Delete every vector belonging to a document. Safe to call even
        if the document was never indexed — a genuine no-op in that case,
        including when Qdrant is unreachable, since there is provably
        nothing there to clean up (only chunks that actually reached
        INDEXED ever got a point upserted)."""
        chunk_ids = [
            str(chunk_id)
            for (chunk_id,) in self.db.query(DocumentChunk.id)
            .filter(
                DocumentChunk.document_id == document_id,
                DocumentChunk.embedding_status == EmbeddingStatus.INDEXED,
            )
            .all()
        ]
        if not chunk_ids:
            return
        self.vector_store.delete(chunk_ids)

    def _mark_batch_failed(self, batch: list[DocumentChunk], exc: Exception) -> None:
        message = f"{type(exc).__name__}: {exc}"[:500]
        for chunk in batch:
            chunk.embedding_status = EmbeddingStatus.FAILED
            chunk.embedding_error = message
        self.db.commit()

    @staticmethod
    def _build_payload(chunk: DocumentChunk, document: Document) -> dict:
        # Metadata only — chunk text is deliberately not duplicated into
        # Qdrant's payload. See app/services/vectorstore/qdrant.py module
        # docstring / the Phase 3 report for the tradeoff.
        return {
            "document_id": str(document.id),
            "document_name": document.original_filename,
            "chunk_id": str(chunk.id),
            "page_id": str(chunk.page_id) if chunk.page_id else None,
            "page_number": chunk.chunk_metadata.get("page_number"),
            "section": chunk.chunk_metadata.get("section"),
            "chunk_index": chunk.chunk_index,
        }

    def _get_document(self, document_id, owner_id) -> Document:
        # Ownership predicate directly in the query — see
        # IngestionService.get_document for why this is fetch-with-filter,
        # not fetch-then-compare, and why the 404 is indistinguishable
        # from a genuinely nonexistent id.
        document = (
            self.db.query(Document)
            .filter(Document.id == document_id, Document.owner_id == owner_id)
            .first()
        )
        if document is None:
            raise DocumentNotFoundError(f"Document {document_id} not found")
        return document
