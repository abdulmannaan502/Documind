"""RetrievalService: coordinates DenseRetriever + LexicalRetriever + RRFFusion + Reranker.

Execution is sequential, not parallel, on purpose: both retrievers are
handed the same SQLAlchemy Session (the standard one-session-per-request
pattern used throughout this codebase — DenseRetriever needs it to
resolve chunk text from Postgres, LexicalRetriever needs it to query
Postgres directly), and a Session is not safe to use from two threads at
once. Running them concurrently would need a second Session (and the
lifecycle complexity that comes with managing one per request), which
this phase's scale doesn't justify — correctness over premature
optimization, per the brief.

Partial-failure handling: each retriever's own infrastructure failure
(Qdrant down / Postgres full-text query failing) is caught here, logged,
and turned into "that retriever produced 0 candidates and is marked
unavailable" rather than failing the whole search — see search() below
for exactly how the fallback is chosen.

Reranking stage: the reranker is not a FastAPI-resolved dependency —
RetrievalService is handed a *factory function* (get_reranker, an
lru_cache'd callable) and only calls it once it has already decided
reranking should actually happen for this request (non-empty candidate
pool, more than one candidate, RERANKER_ENABLED=true). That's what makes
"don't load the model for an empty/single-candidate search" possible:
Depends() resolves before a route body runs, so an eagerly-injected
Reranker instance couldn't be skipped this way.

Resource protection (Phase 7): `embedding_limiter`/`rerank_limiter` are
optional ConcurrencyLimiters (app/core/concurrency.py) — when supplied,
dense retrieval (which embeds the query) and reranking each acquire a
non-blocking semaphore slot before running, raising
TooManyConcurrentRequestsError immediately if the process is already at
its configured concurrency cap, rather than queueing. Both default to
None (no limiting) so every existing caller that doesn't pass them keeps
behaving exactly as before.
"""
import logging
import time
from contextlib import nullcontext
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Callable

from app.retrieval.dense import DenseRetriever
from app.retrieval.exceptions import DenseRetrieverUnavailableError, LexicalRetrieverUnavailableError
from app.retrieval.fusion import RRFFusion
from app.retrieval.lexical import LexicalRetriever
from app.retrieval.result import RetrievalResult
from app.services.vectorstore.exceptions import VectorStoreUnavailableError

if TYPE_CHECKING:
    from app.core.concurrency import ConcurrencyLimiter
    from app.reranking.base import Reranker

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SearchTimings:
    dense_ms: float
    lexical_ms: float
    fusion_ms: float
    rerank_ms: float
    total_ms: float


@dataclass(frozen=True)
class SearchOutcome:
    query: str
    results: list[RetrievalResult]
    # "hybrid_rrf" | "hybrid_rrf_reranked" | "dense_only" | "dense_only_reranked"
    # | "lexical_only" | "lexical_only_reranked" | "unavailable"
    strategy: str
    dense_available: bool
    lexical_available: bool
    reranking_enabled: bool
    reranking_available: bool
    dense_candidates: int
    lexical_candidates: int
    rerank_candidates: int
    timings: SearchTimings


class RetrievalService:
    def __init__(
        self,
        dense_retriever: DenseRetriever,
        lexical_retriever: LexicalRetriever,
        fusion: RRFFusion,
        *,
        reranker_factory: Callable[[], "Reranker"] | None,
        reranking_enabled: bool,
        rerank_candidate_k: int,
        embedding_limiter: "ConcurrencyLimiter | None" = None,
        rerank_limiter: "ConcurrencyLimiter | None" = None,
    ) -> None:
        self.dense_retriever = dense_retriever
        self.lexical_retriever = lexical_retriever
        self.fusion = fusion
        self._reranker_factory = reranker_factory
        self.reranking_enabled = reranking_enabled and reranker_factory is not None
        self.rerank_candidate_k = rerank_candidate_k
        self._embedding_limiter = embedding_limiter
        self._rerank_limiter = rerank_limiter

    def search(self, query: str, *, top_k: int) -> SearchOutcome:
        total_start = time.perf_counter()

        # When reranking, fetch a wider candidate pool than the caller's
        # requested top_k — the reranker narrows it back down at the end.
        # When not reranking, this stays exactly top_k, matching Phase 4.
        pool_size = self.rerank_candidate_k if self.reranking_enabled else top_k

        dense_results, dense_available, dense_ms = self._run_dense(query)
        lexical_results, lexical_available, lexical_ms = self._run_lexical(query)

        fusion_start = time.perf_counter()
        if dense_available and lexical_available:
            base_strategy = "hybrid_rrf"
            candidates = self.fusion.fuse(dense_results, lexical_results, top_k=pool_size)
        elif dense_available:
            base_strategy = "dense_only"
            candidates = [replace(r, retrieval_method="dense") for r in dense_results[:pool_size]]
        elif lexical_available:
            base_strategy = "lexical_only"
            candidates = [replace(r, retrieval_method="lexical") for r in lexical_results[:pool_size]]
        else:
            # Both retrievers are down — honest empty result, not a
            # fabricated one. See docstring / Phase 4 report for why this
            # is a 200 with dense_available=lexical_available=false
            # rather than an HTTP error.
            base_strategy = "unavailable"
            candidates = []
        fusion_ms = (time.perf_counter() - fusion_start) * 1000

        strategy = base_strategy
        reranking_available = False
        rerank_candidates = 0
        rerank_ms = 0.0

        if not self.reranking_enabled:
            results = candidates[:top_k]
        elif not candidates:
            # Do not load the reranker for an empty candidate pool.
            results = []
        elif len(candidates) == 1:
            # Technically unnecessary to run a cross-encoder over a single
            # candidate — its relative order can't change. Skip invoking
            # the model (and thus never trigger a load) but the request
            # still counts as "reranking available", just not exercised.
            results = candidates
            reranking_available = True
        else:
            reranker = self._reranker_factory()  # lazy load — first real use, cached after
            rerank_start = time.perf_counter()
            with self._rerank_limiter.acquire() if self._rerank_limiter else nullcontext():
                reranked = reranker.rerank(query, candidates)
            rerank_ms = (time.perf_counter() - rerank_start) * 1000
            rerank_candidates = len(candidates)
            reranking_available = True
            strategy = f"{base_strategy}_reranked"
            results = reranked[:top_k]

        total_ms = (time.perf_counter() - total_start) * 1000

        return SearchOutcome(
            query=query,
            results=results,
            strategy=strategy,
            dense_available=dense_available,
            lexical_available=lexical_available,
            reranking_enabled=self.reranking_enabled,
            reranking_available=reranking_available,
            dense_candidates=len(dense_results),
            lexical_candidates=len(lexical_results),
            rerank_candidates=rerank_candidates,
            timings=SearchTimings(
                dense_ms=dense_ms, lexical_ms=lexical_ms, fusion_ms=fusion_ms, rerank_ms=rerank_ms, total_ms=total_ms
            ),
        )

    def _run_dense(self, query: str) -> tuple[list[RetrievalResult], bool, float]:
        start = time.perf_counter()
        try:
            with self._embedding_limiter.acquire() if self._embedding_limiter else nullcontext():
                results = self.dense_retriever.retrieve(query)
        except VectorStoreUnavailableError:
            logger.error("Dense retrieval unavailable (Qdrant unreachable)")
            return [], False, (time.perf_counter() - start) * 1000
        except DenseRetrieverUnavailableError:
            logger.error("Dense retrieval unavailable (PostgreSQL metadata lookup failed)")
            return [], False, (time.perf_counter() - start) * 1000
        return results, True, (time.perf_counter() - start) * 1000

    def _run_lexical(self, query: str) -> tuple[list[RetrievalResult], bool, float]:
        start = time.perf_counter()
        try:
            results = self.lexical_retriever.retrieve(query)
        except LexicalRetrieverUnavailableError:
            logger.error("Lexical retrieval unavailable (PostgreSQL full-text search failed)")
            return [], False, (time.perf_counter() - start) * 1000
        return results, True, (time.perf_counter() - start) * 1000
