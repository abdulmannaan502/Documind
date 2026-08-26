"""Qdrant implementation of VectorStore.

Knows nothing about embedding models — dimension is passed in by the
caller (the indexing service, which gets it from the EmbeddingProvider).
"""
import logging

from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from qdrant_client.models import Distance, PointIdsList, PointStruct, VectorParams

from app.services.vectorstore.base import ScoredPoint, VectorPoint, VectorStore
from app.services.vectorstore.exceptions import VectorStoreUnavailableError

logger = logging.getLogger(__name__)


class QdrantVectorStore(VectorStore):
    def __init__(self, url: str, collection_name: str, *, api_key: str | None = None) -> None:
        self.collection_name = collection_name
        self._client = QdrantClient(url=url, api_key=api_key)

    def create_collection(self, *, dimension: int) -> None:
        with self._translate_errors():
            if self._client.collection_exists(self.collection_name):
                return
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=dimension, distance=Distance.COSINE),
            )
            logger.info("Created Qdrant collection %r (dim=%d, cosine)", self.collection_name, dimension)

    def delete_collection(self) -> None:
        with self._translate_errors():
            if not self._client.collection_exists(self.collection_name):
                return
            self._client.delete_collection(self.collection_name)

    def upsert(self, points: list[VectorPoint]) -> None:
        if not points:
            return
        with self._translate_errors():
            self._client.upsert(
                collection_name=self.collection_name,
                points=[PointStruct(id=p.id, vector=p.vector, payload=p.payload) for p in points],
            )
        logger.info("Upserted %d point(s) into collection %r", len(points), self.collection_name)

    def delete(self, point_ids: list[str]) -> None:
        if not point_ids:
            return
        with self._translate_errors():
            if not self._client.collection_exists(self.collection_name):
                return
            self._client.delete(
                collection_name=self.collection_name,
                points_selector=PointIdsList(points=point_ids),
            )
        logger.info("Deleted %d point(s) from collection %r", len(point_ids), self.collection_name)

    def count(self) -> int:
        with self._translate_errors():
            if not self._client.collection_exists(self.collection_name):
                return 0
            return self._client.count(collection_name=self.collection_name, exact=True).count

    def search(self, vector: list[float], *, top_k: int) -> list[ScoredPoint]:
        with self._translate_errors():
            if not self._client.collection_exists(self.collection_name):
                return []
            hits = self._client.search(
                collection_name=self.collection_name,
                query_vector=vector,
                limit=top_k,
                with_payload=True,
            )
            return [ScoredPoint(id=str(hit.id), score=hit.score, payload=hit.payload or {}) for hit in hits]

    def _translate_errors(self):
        return _ErrorTranslator()


class _ErrorTranslator:
    """Turns connection failures into a clear, typed VectorStoreUnavailableError
    instead of letting a raw connection exception (or a generic 500) surface.

    qdrant-client raises ResponseHandlingException for network-level
    failures (connection refused, timeout, DNS failure, ...) — that's
    "Qdrant is unreachable". UnexpectedResponse means Qdrant *did* answer,
    just with an error status (e.g. a bad request) — that's a real bug,
    not an availability problem, so it's left to surface as-is.
    """

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, _tb):
        if exc is None:
            return False
        if isinstance(exc, UnexpectedResponse):
            return False
        if isinstance(exc, (ResponseHandlingException, ConnectionError, TimeoutError, OSError)):
            raise VectorStoreUnavailableError(f"Qdrant is unavailable: {exc}") from exc
        return False
