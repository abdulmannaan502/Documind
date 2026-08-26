"""Embedding provider interface.

Deliberately narrow — two methods and a dimension. Nothing about vector
storage, similarity search, or any particular vendor leaks through this
boundary, so swapping the implementation (a different local model, or a
hosted API in a later phase) never touches callers.
"""
from typing import Protocol


class EmbeddingProvider(Protocol):
    @property
    def dimension(self) -> int:
        """The vector size this provider produces, read from the loaded model."""

    @property
    def model_name(self) -> str:
        """Identifier for the embedding model in use (stored alongside indexed chunks)."""

    def embed_text(self, text: str) -> list[float]:
        """Embed a single string."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of strings, preserving order."""
