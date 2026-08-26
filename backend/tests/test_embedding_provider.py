"""Unit tests for the embedding provider contract, using FakeEmbeddingProvider.

No model download, no torch — see test_embedding_provider_real.py (marked
`model`) for tests against the actual sentence-transformers model.
"""
import math

from app.embedding.fake import FakeEmbeddingProvider


def test_embed_text_returns_a_vector_of_the_configured_dimension():
    provider = FakeEmbeddingProvider(dimension=16)
    vector = provider.embed_text("hello world")
    assert isinstance(vector, list)
    assert len(vector) == 16
    assert all(isinstance(v, float) for v in vector)


def test_embed_texts_returns_one_vector_per_input_in_order():
    provider = FakeEmbeddingProvider(dimension=8)
    vectors = provider.embed_texts(["a", "b", "c"])
    assert len(vectors) == 3
    assert all(len(v) == 8 for v in vectors)
    # Order is preserved: embedding "a" alone matches its position in the batch.
    assert vectors[0] == provider.embed_text("a")
    assert vectors[1] == provider.embed_text("b")


def test_embed_texts_handles_empty_batch():
    provider = FakeEmbeddingProvider()
    assert provider.embed_texts([]) == []


def test_same_text_produces_the_same_vector():
    provider = FakeEmbeddingProvider()
    assert provider.embed_text("deterministic") == provider.embed_text("deterministic")


def test_different_text_produces_different_vectors():
    provider = FakeEmbeddingProvider()
    assert provider.embed_text("alpha") != provider.embed_text("beta")


def test_vectors_are_normalized():
    provider = FakeEmbeddingProvider(dimension=32)
    vector = provider.embed_text("normalize me")
    norm = math.sqrt(sum(v * v for v in vector))
    assert math.isclose(norm, 1.0, rel_tol=1e-6)


def test_dimension_and_model_name_properties():
    provider = FakeEmbeddingProvider(dimension=12, model_name="my-fake-model")
    assert provider.dimension == 12
    assert provider.model_name == "my-fake-model"
