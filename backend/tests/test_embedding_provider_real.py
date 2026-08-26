"""Tests against the real, configured embedding model.

Downloads/loads BAAI/bge-small-en-v1.5 (or whatever EMBEDDING_MODEL is
set to) via sentence-transformers/torch — slow and network-dependent, so
these are excluded from the default test run (see pytest.ini) and must
be run explicitly:

    pytest -m model
"""
import math

import pytest

pytestmark = pytest.mark.model


@pytest.fixture(scope="module")
def provider():
    from app.embedding.sentence_transformer_provider import SentenceTransformerEmbeddingProvider

    return SentenceTransformerEmbeddingProvider("BAAI/bge-small-en-v1.5", device="cpu", normalize=True)


def test_dimension_matches_the_actual_model_not_a_hardcoded_guess(provider):
    # bge-small-en-v1.5 is a 384-dim model — asserted here as a sanity
    # check, but the provider itself reads this from the loaded model.
    assert provider.dimension == 384


def test_embed_text_shape(provider):
    vector = provider.embed_text("The quick brown fox jumps over the lazy dog.")
    assert len(vector) == provider.dimension


def test_embed_texts_batch_shape(provider):
    vectors = provider.embed_texts(["first sentence", "second sentence", "third sentence"])
    assert len(vectors) == 3
    assert all(len(v) == provider.dimension for v in vectors)


def test_deterministic_for_the_same_input(provider):
    a = provider.embed_text("deterministic embedding check")
    b = provider.embed_text("deterministic embedding check")
    assert a == b


def test_normalized_embeddings_have_unit_length(provider):
    vector = provider.embed_text("normalization check")
    norm = math.sqrt(sum(v * v for v in vector))
    assert math.isclose(norm, 1.0, rel_tol=1e-3)


def test_normalize_flag_is_threaded_through_to_the_model(monkeypatch):
    # bge-small-en-v1.5's raw sentence embeddings already happen to sit
    # very close to unit length even without explicit normalization, so
    # asserting on the resulting norm can't distinguish the two modes for
    # this particular model. Assert on the call itself instead: the
    # configured `normalize` flag must reach SentenceTransformer.encode().
    from app.embedding.sentence_transformer_provider import SentenceTransformerEmbeddingProvider

    provider = SentenceTransformerEmbeddingProvider("BAAI/bge-small-en-v1.5", device="cpu", normalize=False)

    captured = {}
    original_encode = provider._model.encode

    def _spy_encode(texts, **kwargs):
        captured.update(kwargs)
        return original_encode(texts, **kwargs)

    monkeypatch.setattr(provider._model, "encode", _spy_encode)
    provider.embed_text("normalization check")

    assert captured["normalize_embeddings"] is False


def test_bad_model_name_raises_a_clear_error_no_silent_fallback():
    from app.embedding.exceptions import EmbeddingModelLoadError
    from app.embedding.sentence_transformer_provider import SentenceTransformerEmbeddingProvider

    with pytest.raises(EmbeddingModelLoadError):
        SentenceTransformerEmbeddingProvider("this-model-definitely-does-not-exist/xyz")
