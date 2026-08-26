"""Unit tests for DenseRetriever: mocked embedding provider + fake Qdrant.

No real model, no real Qdrant — see tests/integration/test_hybrid_retrieval_integration.py
for the same behavior against real infrastructure.
"""
import uuid
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError

from app.retrieval.dense import DenseRetriever
from app.retrieval.exceptions import DenseRetrieverUnavailableError
from app.services.vectorstore.base import ScoredPoint, VectorPoint
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.fake import FakeVectorStore


class _RecordingEmbeddingProvider:
    """Deterministic + records what it was asked to embed, so a test can
    assert the query actually reached the embedding step."""

    dimension = 4
    model_name = "recording-fake"

    def __init__(self):
        self.embedded_texts: list[str] = []

    def embed_text(self, text: str) -> list[float]:
        self.embedded_texts.append(text)
        return [0.1, 0.2, 0.3, 0.4]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_text(t) for t in texts]


class _AlwaysDownVectorStore:
    def create_collection(self, *, dimension):
        raise VectorStoreUnavailableError("simulated outage")

    def delete_collection(self):
        raise VectorStoreUnavailableError("simulated outage")

    def upsert(self, points):
        raise VectorStoreUnavailableError("simulated outage")

    def delete(self, point_ids):
        raise VectorStoreUnavailableError("simulated outage")

    def count(self):
        raise VectorStoreUnavailableError("simulated outage")

    def search(self, vector, *, top_k):
        raise VectorStoreUnavailableError("simulated outage")


def test_query_is_embedded(db_session, make_completed_document):
    document = make_completed_document(chunk_count=1)
    chunk = document.chunks[0]

    provider = _RecordingEmbeddingProvider()
    store = FakeVectorStore()
    store.create_collection(dimension=4)
    store.upsert([VectorPoint(id=str(chunk.id), vector=[0.1, 0.2, 0.3, 0.4], payload={})])

    retriever = DenseRetriever(db_session, provider, store, top_k=10, owner_id=document.owner_id)
    retriever.retrieve("what is the leave policy?")

    assert provider.embedded_texts == ["what is the leave policy?"]


def test_correct_top_k_sent_to_vector_store(db_session, make_completed_document):
    document = make_completed_document(chunk_count=3)

    provider = _RecordingEmbeddingProvider()
    store = FakeVectorStore()
    store.create_collection(dimension=4)
    for chunk in document.chunks:
        store.upsert([VectorPoint(id=str(chunk.id), vector=[0.1, 0.2, 0.3, 0.4], payload={})])

    captured = {}
    original_search = store.search

    def _spy_search(vector, *, top_k):
        captured["top_k"] = top_k
        return original_search(vector, top_k=top_k)

    store.search = _spy_search

    retriever = DenseRetriever(db_session, provider, store, top_k=10, owner_id=document.owner_id)
    retriever.retrieve("query", top_k=2)

    assert captured["top_k"] == 2


def test_qdrant_hits_are_mapped_to_db_chunks(db_session, make_completed_document):
    document = make_completed_document(chunk_count=2, texts=["first chunk text", "second chunk text"])
    chunk0, chunk1 = document.chunks

    provider = _RecordingEmbeddingProvider()
    store = FakeVectorStore()
    store.create_collection(dimension=4)
    # chunk1's vector is closer to the query vector -> should rank first
    store.upsert(
        [
            VectorPoint(id=str(chunk0.id), vector=[0.0, 1.0, 0.0, 0.0], payload={}),
            VectorPoint(id=str(chunk1.id), vector=[0.1, 0.2, 0.3, 0.4], payload={}),
        ]
    )

    retriever = DenseRetriever(db_session, provider, store, top_k=10, owner_id=document.owner_id)
    results = retriever.retrieve("query")

    assert len(results) == 2
    assert results[0].chunk_id == str(chunk1.id)
    assert results[0].text == "second chunk text"
    assert results[0].document_id == str(document.id)
    assert results[0].document_name == document.original_filename
    assert results[0].dense_rank == 1
    assert results[0].retrieval_method == "dense"


def test_hit_referencing_a_missing_chunk_is_skipped_not_crashed(db_session, make_completed_document):
    document = make_completed_document(chunk_count=1)
    chunk = document.chunks[0]

    provider = _RecordingEmbeddingProvider()
    store = FakeVectorStore()
    store.create_collection(dimension=4)
    store.upsert(
        [
            VectorPoint(id=str(chunk.id), vector=[0.1, 0.2, 0.3, 0.4], payload={}),
            VectorPoint(id=str(uuid.uuid4()), vector=[0.1, 0.2, 0.3, 0.4], payload={}),  # no matching DB row
        ]
    )

    retriever = DenseRetriever(db_session, provider, store, top_k=10, owner_id=document.owner_id)
    results = retriever.retrieve("query")  # must not raise

    assert len(results) == 1
    assert results[0].chunk_id == str(chunk.id)


def test_empty_qdrant_results_returns_empty_list(db_session):
    provider = _RecordingEmbeddingProvider()
    store = FakeVectorStore()
    store.create_collection(dimension=4)  # empty collection, nothing upserted

    retriever = DenseRetriever(db_session, provider, store, top_k=10, owner_id=uuid.uuid4())
    assert retriever.retrieve("query") == []


def test_qdrant_unavailable_propagates_as_a_clear_error(db_session):
    provider = _RecordingEmbeddingProvider()
    retriever = DenseRetriever(db_session, provider, _AlwaysDownVectorStore(), top_k=10, owner_id=uuid.uuid4())

    with pytest.raises(VectorStoreUnavailableError):
        retriever.retrieve("query")


def test_postgres_unavailable_during_metadata_lookup_propagates_as_a_clear_error():
    """DenseRetriever gets a hit from Qdrant just fine, but resolving it
    back to text/metadata needs PostgreSQL too — if that's down, dense
    retrieval must fail with a distinct, clear error, not a raw
    SQLAlchemy exception or (worse) a silent empty result."""
    provider = _RecordingEmbeddingProvider()
    store = FakeVectorStore()
    store.create_collection(dimension=4)
    store.upsert([VectorPoint(id=str(uuid.uuid4()), vector=[0.1, 0.2, 0.3, 0.4], payload={})])

    db = MagicMock()
    db.query.side_effect = OperationalError("SELECT 1", {}, Exception("connection refused"))

    retriever = DenseRetriever(db, provider, store, top_k=10, owner_id=uuid.uuid4())

    with pytest.raises(DenseRetrieverUnavailableError):
        retriever.retrieve("query")
