"""Lexical retrieval via PostgreSQL native full-text search.

Uses websearch_to_tsquery — it accepts natural user queries (quoted
phrases, "-word" exclusion, implicit AND between terms) the way a search
engine's query box does, rather than requiring tsquery's own operator
syntax (`&`, `|`, `!`). Matches against document_chunks.search_vector,
the GIN-indexed generated column from the Phase 4 migration — never
recomputes to_tsvector(text) per row at query time.
"""
import logging
import uuid

from sqlalchemy import column, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk
from app.retrieval.exceptions import LexicalRetrieverUnavailableError
from app.retrieval.result import RetrievalResult

logger = logging.getLogger(__name__)

# document_chunks.search_vector is not an ORM-mapped column (see
# app/models/document.py for why) — referenced here as a raw column
# expression instead, valid only inside a query against DocumentChunk.
_search_vector = column("search_vector")


class LexicalRetriever:
    def __init__(self, db: Session, language: str, top_k: int, owner_id: uuid.UUID) -> None:
        self.db = db
        self.language = language
        self.top_k = top_k
        # Authorization boundary (Phase 8) — see DenseRetriever's owner_id
        # docstring; this retriever already joins Document for every row,
        # so the ownership predicate is one extra filter() clause.
        self.owner_id = owner_id

    def retrieve(self, query: str, top_k: int | None = None) -> list[RetrievalResult]:
        k = top_k or self.top_k
        tsquery = func.websearch_to_tsquery(self.language, query)
        rank_expr = func.ts_rank(_search_vector, tsquery)

        try:
            rows = (
                self.db.query(DocumentChunk, Document, rank_expr.label("rank"))
                .join(Document, DocumentChunk.document_id == Document.id)
                .filter(_search_vector.op("@@")(tsquery), Document.owner_id == self.owner_id)
                # rank desc, chunk id as a deterministic tiebreaker for
                # equally-ranked rows.
                .order_by(rank_expr.desc(), DocumentChunk.id)
                .limit(k)
                .all()
            )
        except SQLAlchemyError as exc:
            logger.error("Lexical retrieval failed: %s", type(exc).__name__)
            raise LexicalRetrieverUnavailableError(
                f"PostgreSQL full-text search is unavailable: {type(exc).__name__}"
            ) from exc

        results: list[RetrievalResult] = []
        for rank, (chunk, document, score) in enumerate(rows, start=1):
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
                    score=float(score),
                    retrieval_method="lexical",
                    lexical_rank=rank,
                    lexical_score=float(score),
                )
            )
        return results
