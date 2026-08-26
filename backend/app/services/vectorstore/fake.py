"""In-memory VectorStore for tests — no running Qdrant required."""
import math

from app.services.vectorstore.base import ScoredPoint, VectorPoint, VectorStore


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (norm_a * norm_b)


class FakeVectorStore(VectorStore):
    def __init__(self) -> None:
        self._points: dict[str, VectorPoint] = {}
        self._collection_created = False
        self.dimension: int | None = None

    def create_collection(self, *, dimension: int) -> None:
        self._collection_created = True
        self.dimension = dimension

    def delete_collection(self) -> None:
        self._collection_created = False
        self._points.clear()
        self.dimension = None

    def upsert(self, points: list[VectorPoint]) -> None:
        for point in points:
            self._points[point.id] = point

    def delete(self, point_ids: list[str]) -> None:
        for point_id in point_ids:
            self._points.pop(point_id, None)

    def count(self) -> int:
        return len(self._points)

    def search(self, vector: list[float], *, top_k: int) -> list[ScoredPoint]:
        # Mirrors Qdrant's COSINE distance metric so ordering behaves the
        # same way a real DenseRetriever unit test would see it.
        scored = [
            ScoredPoint(id=p.id, score=_cosine_similarity(vector, p.vector), payload=p.payload)
            for p in self._points.values()
        ]
        scored.sort(key=lambda sp: sp.score, reverse=True)
        return scored[:top_k]
