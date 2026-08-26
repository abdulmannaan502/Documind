"""Dense (vector) retrieval: query -> embedding -> Qdrant -> DB-resolved results.

No chunk text is duplicated in Qdrant (see Phase 3) — every hit's payload
only carries chunk_id, which is used to resolve the actual text/metadata
from PostgreSQL here.
"""
import logging
import uuid

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.embedding.base import EmbeddingProvider
from app.models.document import Document, DocumentChunk
from app.retrieval.exceptions import DenseRetrieverUnavailableError
from app.retrieval.result import RetrievalResult
from app.services.vectorstore.base import VectorStore

logger = logging.getLogger(__name__)


class DenseRetriever:
    def __init__(
        self,
        db: Session,
        embedding_provider: EmbeddingProvider,
        vector_store: VectorStore,
        top_k: int,
        owner_id: uuid.UUID,
    ) -> None:
        self.db = db
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store
        self.top_k = top_k
        # Authorization boundary (Phase 8): Qdrant has no notion of
        # ownership (it only stores document_id, not owner_id — see
        # app/indexing/service.py's payload builder), so every hit is
        # authorization-checked here, at the point chunk metadata is
        # resolved from PostgreSQL — the authoritative ownership source —
        # before it ever reaches fusion/reranking/context/generation.
        self.owner_id = owner_id

    def retrieve(self, query: str, top_k: int | None = None) -> list[RetrievalResult]:
        """Raises VectorStoreUnavailableError if Qdrant can't be reached,
        or DenseRetrieverUnavailableError if PostgreSQL (needed for the
        chunk_id -> text/metadata resolution step) can't be reached —
        deliberately not caught here, so the caller (RetrievalService)
        decides how to degrade."""
        k = top_k or self.top_k
        query_vector = self.embedding_provider.embed_text(query)
        hits = self.vector_store.search(query_vector, top_k=k)
        if not hits:
            return []

        chunk_ids: list[uuid.UUID] = []
        for hit in hits:
            try:
                chunk_ids.append(uuid.UUID(hit.id))
            except ValueError:
                logger.warning("Dense hit had a non-UUID point id; skipping")

        try:
            chunks_by_id = {
                c.id: c for c in self.db.query(DocumentChunk).filter(DocumentChunk.id.in_(chunk_ids)).all()
            }
            document_ids = {c.document_id for c in chunks_by_id.values()}
            # Ownership filter directly in the query — chunks belonging to
            # a document this owner doesn't own are simply never resolved
            # into `documents_by_id`, which is what causes the loop below
            # to silently drop those hits (via the `document is None`
            # check that already existed for the Qdrant/Postgres-drift
            # case) rather than filtering them out after the fact.
            documents_by_id = {
                d.id: d
                for d in self.db.query(Document)
                .filter(Document.id.in_(document_ids), Document.owner_id == self.owner_id)
                .all()
            }
        except SQLAlchemyError as exc:
            logger.error("Dense retrieval's PostgreSQL metadata lookup failed: %s", type(exc).__name__)
            raise DenseRetrieverUnavailableError(
                f"PostgreSQL is unavailable for dense retrieval's chunk lookup: {type(exc).__name__}"
            ) from exc

        results: list[RetrievalResult] = []
        for rank, hit in enumerate(hits, start=1):
            try:
                chunk_id = uuid.UUID(hit.id)
            except ValueError:
                continue

            chunk = chunks_by_id.get(chunk_id)
            if chunk is None:
                # The vector store and Postgres briefly disagreed (e.g. a
                # chunk was deleted after this point was indexed but
                # before the vector was cleaned up) — skip it rather than
                # fail the whole search.
                logger.warning("Dense hit references a chunk no longer in PostgreSQL; skipping")
                continue

            document = documents_by_id.get(chunk.document_id)
            if document is None:
                continue

            results.append(
                RetrievalResult(
                    chunk_id=str(chunk.id),
                    document_id=str(chunk.document_id),
                    document_name=document.original_filename,
                    page_id=str(chunk.page_id) if chunk.page_id else None,
                    page_number=chunk.chunk_metadata.get("page_number"),
                    section=chunk.chunk_metadata.get("section"),
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    score=hit.score,
                    retrieval_method="dense",
                    dense_rank=rank,
                    dense_score=hit.score,
                )
            )
        return results
