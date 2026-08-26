"""Integration tests for QdrantVectorStore against a real Qdrant instance.

Skipped unless Qdrant is reachable at settings.QDRANT_URL. A dedicated,
disposable collection is used and torn down after each test.
"""
import uuid

import pytest

from app.core.config import get_settings
from app.services.vectorstore.base import VectorPoint
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.qdrant import QdrantVectorStore

def _qdrant_reachable() -> bool:
    try:
        settings = get_settings()
        QdrantVectorStore(settings.QDRANT_URL, "documind_connectivity_check").count()
        return True
    except VectorStoreUnavailableError:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _qdrant_reachable(), reason="Qdrant is not reachable at QDRANT_URL"),
]


@pytest.fixture
def store():
    settings = get_settings()
    collection_name = f"documind_test_{uuid.uuid4().hex[:8]}"
    vector_store = QdrantVectorStore(settings.QDRANT_URL, collection_name)
    yield vector_store
    vector_store.delete_collection()


def _point(value: float = 0.1) -> VectorPoint:
    point_id = str(uuid.uuid4())
    return VectorPoint(id=point_id, vector=[value, value, value, value], payload={"chunk_id": point_id})


def test_create_collection_is_idempotent(store):
    store.create_collection(dimension=4)
    store.create_collection(dimension=4)  # must not raise / must not duplicate
    assert store.count() == 0


def test_upsert_and_count(store):
    store.create_collection(dimension=4)
    points = [_point(0.1), _point(0.2), _point(0.3)]
    store.upsert(points)
    assert store.count() == 3


def test_reindexing_same_point_ids_does_not_increase_count(store):
    store.create_collection(dimension=4)
    points = [_point(0.1) for _ in range(5)]
    stable_id_points = [VectorPoint(id=str(uuid.uuid4()), vector=[0.1, 0.1, 0.1, 0.1], payload={}) for _ in range(5)]

    store.upsert(stable_id_points)
    assert store.count() == 5

    # Re-upsert the exact same point ids with different vectors — this is
    # what re-indexing the same DocumentChunks looks like.
    updated = [VectorPoint(id=p.id, vector=[0.9, 0.9, 0.9, 0.9], payload={}) for p in stable_id_points]
    store.upsert(updated)
    assert store.count() == 5  # unchanged, not 10


def test_delete_points_reduces_count_to_zero(store):
    store.create_collection(dimension=4)
    points = [_point() for _ in range(4)]
    store.upsert(points)
    assert store.count() == 4

    store.delete([p.id for p in points])
    assert store.count() == 0


def test_count_on_nonexistent_collection_is_zero(store):
    # store fixture never called create_collection — collection doesn't exist yet.
    assert store.count() == 0


def test_delete_on_nonexistent_collection_does_not_raise(store):
    store.delete([str(uuid.uuid4())])


def test_delete_collection_then_count_is_zero(store):
    store.create_collection(dimension=4)
    store.upsert([_point()])
    assert store.count() == 1

    store.delete_collection()
    assert store.count() == 0


def test_search_returns_nearest_points_best_first(store):
    store.create_collection(dimension=4)
    close = VectorPoint(id=str(uuid.uuid4()), vector=[1.0, 0.0, 0.0, 0.0], payload={"label": "close"})
    far = VectorPoint(id=str(uuid.uuid4()), vector=[0.0, 1.0, 0.0, 0.0], payload={"label": "far"})
    store.upsert([far, close])

    hits = store.search([0.9, 0.1, 0.0, 0.0], top_k=2)

    assert len(hits) == 2
    assert hits[0].id == close.id
    assert hits[0].payload["label"] == "close"
    assert hits[0].score >= hits[1].score


def test_search_respects_top_k(store):
    store.create_collection(dimension=4)
    store.upsert([_point(0.1) for _ in range(5)])

    hits = store.search([0.1, 0.1, 0.1, 0.1], top_k=2)
    assert len(hits) == 2


def test_search_on_empty_collection_returns_empty_list(store):
    store.create_collection(dimension=4)
    assert store.search([0.1, 0.1, 0.1, 0.1], top_k=10) == []


def test_search_on_nonexistent_collection_returns_empty_list(store):
    assert store.search([0.1, 0.1, 0.1, 0.1], top_k=10) == []
