"""Unit tests for the VectorStore contract, using the in-memory fake.

See tests/integration/test_qdrant_integration.py for the same contract
exercised against a real Qdrant instance.
"""
from app.services.vectorstore.base import VectorPoint
from app.services.vectorstore.fake import FakeVectorStore


def _point(id_: str, value: float = 0.1) -> VectorPoint:
    return VectorPoint(id=id_, vector=[value, value, value], payload={"chunk_id": id_})


def test_count_is_zero_before_anything_is_upserted():
    store = FakeVectorStore()
    store.create_collection(dimension=3)
    assert store.count() == 0


def test_upsert_adds_points():
    store = FakeVectorStore()
    store.create_collection(dimension=3)
    store.upsert([_point("a"), _point("b")])
    assert store.count() == 2


def test_upsert_with_same_id_updates_rather_than_duplicates():
    store = FakeVectorStore()
    store.create_collection(dimension=3)
    store.upsert([_point("a", value=0.1)])
    store.upsert([_point("a", value=0.9)])

    assert store.count() == 1
    assert store._points["a"].vector == [0.9, 0.9, 0.9]


def test_delete_removes_points():
    store = FakeVectorStore()
    store.create_collection(dimension=3)
    store.upsert([_point("a"), _point("b")])
    store.delete(["a"])
    assert store.count() == 1


def test_delete_is_a_noop_for_unknown_ids():
    store = FakeVectorStore()
    store.create_collection(dimension=3)
    store.delete(["does-not-exist"])  # must not raise
    assert store.count() == 0


def test_delete_collection_clears_all_points():
    store = FakeVectorStore()
    store.create_collection(dimension=3)
    store.upsert([_point("a"), _point("b")])
    store.delete_collection()
    assert store.count() == 0
