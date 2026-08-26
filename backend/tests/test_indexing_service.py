"""Unit tests for IndexingService, using FakeEmbeddingProvider + FakeVectorStore."""
import uuid

import pytest

from app.indexing.exceptions import DocumentNotIndexableError
from app.indexing.service import IndexingService
from app.ingestion.exceptions import DocumentNotFoundError
from app.models.document import Document, DocumentChunk, DocumentStatus, EmbeddingStatus


class _AlwaysFailsEmbeddingProvider:
    dimension = 8
    model_name = "always-fails"

    def embed_text(self, text):
        return self.embed_texts([text])[0]

    def embed_texts(self, texts):
        raise RuntimeError("embedding backend exploded")


def test_index_document_success(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=5)
    service = IndexingService(db_session, embedding_provider, vector_store)

    result = service.index_document(document.id, owner_id=document.owner_id)

    assert result.status == "completed"
    assert result.indexed_chunks == 5
    assert result.failed_chunks == 0
    assert result.embedding_model == embedding_provider.model_name
    assert vector_store.count() == 5

    chunks = db_session.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).all()
    assert all(c.embedding_status == EmbeddingStatus.INDEXED for c in chunks)
    assert all(c.embedding_model == embedding_provider.model_name for c in chunks)
    assert all(c.indexed_at is not None for c in chunks)


def test_index_document_uses_multiple_batches(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=5)
    service = IndexingService(db_session, embedding_provider, vector_store)
    service._batch_size = 2  # forces 3 batches for 5 chunks

    result = service.index_document(document.id, owner_id=document.owner_id)

    assert result.indexed_chunks == 5
    assert vector_store.count() == 5


def test_no_duplicate_point_ids_after_indexing(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=4)
    service = IndexingService(db_session, embedding_provider, vector_store)
    service.index_document(document.id, owner_id=document.owner_id)

    chunk_ids = {
        str(c.id) for c in db_session.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).all()
    }
    assert set(vector_store._points.keys()) == chunk_ids
    assert len(vector_store._points) == len(chunk_ids)


def test_reindexing_does_not_create_duplicate_points(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=5)
    service = IndexingService(db_session, embedding_provider, vector_store)

    service.index_document(document.id, owner_id=document.owner_id)
    assert vector_store.count() == 5

    result = service.index_document(document.id, owner_id=document.owner_id)  # re-index
    assert result.indexed_chunks == 5
    assert vector_store.count() == 5  # still 5, not 10


def test_failed_embedding_marks_chunks_failed_and_indexes_nothing(db_session, make_completed_document):
    document = make_completed_document(chunk_count=3)
    from app.services.vectorstore.fake import FakeVectorStore

    vector_store = FakeVectorStore()
    service = IndexingService(db_session, _AlwaysFailsEmbeddingProvider(), vector_store)

    result = service.index_document(document.id, owner_id=document.owner_id)

    assert result.indexed_chunks == 0
    assert result.failed_chunks == 3
    assert result.status == "partial_failure"
    assert vector_store.count() == 0

    chunks = db_session.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).all()
    assert all(c.embedding_status == EmbeddingStatus.FAILED for c in chunks)
    assert all(c.embedding_error for c in chunks)
    assert all("exploded" in c.embedding_error for c in chunks)


def test_index_status_reflects_current_state(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=4)
    service = IndexingService(db_session, embedding_provider, vector_store)

    before = service.get_index_status(document.id, owner_id=document.owner_id)
    assert before.total_chunks == 4
    assert before.pending == 4
    assert before.indexed == 0

    service.index_document(document.id, owner_id=document.owner_id)

    after = service.get_index_status(document.id, owner_id=document.owner_id)
    assert after.total_chunks == 4
    assert after.pending == 0
    assert after.indexed == 4
    assert after.failed == 0


def test_index_document_raises_for_nonexistent_document(db_session, embedding_provider, vector_store):
    service = IndexingService(db_session, embedding_provider, vector_store)
    with pytest.raises(DocumentNotFoundError):
        service.index_document(uuid.uuid4(), owner_id=uuid.uuid4())


def test_index_document_raises_when_ingestion_not_completed(db_session, embedding_provider, vector_store):
    document = Document(
        filename="x.txt",
        original_filename="x.txt",
        content_type="text/plain",
        file_size=10,
        checksum=uuid.uuid4().hex,
        status=DocumentStatus.PROCESSING,
    )
    db_session.add(document)
    db_session.commit()

    service = IndexingService(db_session, embedding_provider, vector_store)
    with pytest.raises(DocumentNotIndexableError):
        service.index_document(document.id, owner_id=document.owner_id)


def test_index_document_with_no_chunks_is_a_trivial_success(db_session, embedding_provider, vector_store):
    document = Document(
        filename="empty.txt",
        original_filename="empty.txt",
        content_type="text/plain",
        file_size=0,
        checksum=uuid.uuid4().hex,
        status=DocumentStatus.COMPLETED,
    )
    db_session.add(document)
    db_session.commit()

    service = IndexingService(db_session, embedding_provider, vector_store)
    result = service.index_document(document.id, owner_id=document.owner_id)

    assert result.indexed_chunks == 0
    assert result.failed_chunks == 0
    assert vector_store.count() == 0


def test_delete_vectors_for_document(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=3)
    service = IndexingService(db_session, embedding_provider, vector_store)
    service.index_document(document.id, owner_id=document.owner_id)
    assert vector_store.count() == 3

    service.delete_vectors_for_document(document.id)
    assert vector_store.count() == 0


def test_delete_vectors_for_never_indexed_document_is_a_noop(db_session, embedding_provider, vector_store, make_completed_document):
    document = make_completed_document(chunk_count=3)
    service = IndexingService(db_session, embedding_provider, vector_store)

    service.delete_vectors_for_document(document.id)  # never indexed — must not raise
    assert vector_store.count() == 0


class _ExplodesOnAnyCallVectorStore:
    """Simulates Qdrant being completely unreachable."""

    def create_collection(self, *, dimension):
        raise AssertionError("should never be called for a document with no indexed chunks")

    def delete_collection(self):
        raise AssertionError("not used by this test")

    def upsert(self, points):
        raise AssertionError("not used by this test")

    def delete(self, point_ids):
        raise AssertionError("should never be called when there are no INDEXED chunks to clean up")

    def count(self):
        raise AssertionError("not used by this test")


def test_deleting_a_never_indexed_document_does_not_touch_the_vector_store_at_all(
    db_session, embedding_provider, make_completed_document
):
    """A document whose chunks are still PENDING has nothing in Qdrant —
    deleting it must not even attempt a Qdrant call, so it stays possible
    even while Qdrant is completely down."""
    document = make_completed_document(chunk_count=3)
    service = IndexingService(db_session, embedding_provider, _ExplodesOnAnyCallVectorStore())

    service.delete_vectors_for_document(document.id)  # must not raise
