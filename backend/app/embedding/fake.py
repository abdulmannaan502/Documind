"""Deterministic fake EmbeddingProvider for tests.

Produces a fixed-dimension vector from a hash of the input text — same
text always yields the same vector, different text yields a different
one, with no model download or torch dependency involved.
"""
import hashlib
import math


class FakeEmbeddingProvider:
    def __init__(self, dimension: int = 8, model_name: str = "fake-embedding-model") -> None:
        self._dimension = dimension
        self._model_name = model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed_text(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [digest[i % len(digest)] / 255.0 for i in range(self._dimension)]
        norm = math.sqrt(sum(v * v for v in raw)) or 1.0
        return [v / norm for v in raw]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_text(t) for t in texts]
