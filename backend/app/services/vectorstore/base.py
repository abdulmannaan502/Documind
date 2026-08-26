"""VectorStore interface.

`search` was deliberately left out of Phase 3 ("that belongs to the
retrieval phase") — this is that phase, so it's added here now.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class VectorPoint:
    id: str
    vector: list[float]
    payload: dict


@dataclass(frozen=True)
class ScoredPoint:
    id: str
    score: float
    payload: dict


class VectorStore(ABC):
    @abstractmethod
    def create_collection(self, *, dimension: int) -> None:
        """Create the collection if it doesn't already exist. Idempotent."""

    @abstractmethod
    def delete_collection(self) -> None:
        """Delete the collection. No-ops if it doesn't exist."""

    @abstractmethod
    def upsert(self, points: list[VectorPoint]) -> None:
        """Insert or overwrite points by id."""

    @abstractmethod
    def delete(self, point_ids: list[str]) -> None:
        """Remove points by id. No-ops for ids that don't exist."""

    @abstractmethod
    def count(self) -> int:
        """Number of points currently in the collection."""

    @abstractmethod
    def search(self, vector: list[float], *, top_k: int) -> list[ScoredPoint]:
        """Return the top_k nearest points to `vector`, best match first.

        Returns [] for an empty/nonexistent collection — not an error.
        """
