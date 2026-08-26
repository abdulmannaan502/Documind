"""Common retrieval result — the shape every retriever, the fusion
strategy, and the reranker speak, and what the API serializes. Never
carries an internal Qdrant/SQLAlchemy/torch object.

`score` always holds the *current* primary ranking value — RRF score
after fusion, replaced with the cross-encoder's score after reranking.
`rrf_score` and `rerank_score` are kept separately so that replacement
never loses the earlier stage's value.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class RetrievalResult:
    chunk_id: str
    document_id: str
    document_name: str
    page_id: str | None
    page_number: int | None
    section: str | None
    chunk_index: int
    text: str
    score: float
    # "dense" | "lexical" | "hybrid" | "hybrid_reranked"
    retrieval_method: str
    metadata: dict = field(default_factory=dict)

    # Populated by RRFFusion when a chunk came from that retriever — a
    # chunk found by both dense and lexical keeps both, so no retrieval
    # provenance is lost during fusion.
    dense_rank: int | None = None
    lexical_rank: int | None = None
    dense_score: float | None = None
    lexical_score: float | None = None

    # Populated by RRFFusion (the fused score, preserved even after
    # reranking replaces `score`) and by the Reranker respectively.
    rrf_score: float | None = None
    rerank_score: float | None = None
