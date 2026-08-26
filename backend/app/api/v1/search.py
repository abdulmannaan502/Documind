"""Hybrid search API.

Thin by design — all retrieval/fusion/reranking logic lives in
app.retrieval.service.RetrievalService. This route only validates the
request, resolves top_k against configuration, and translates the
outcome to JSON.
"""
import logging

from fastapi import APIRouter, Depends, status

from app.api.deps import get_retrieval_service
from app.core.concurrency import TooManyConcurrentRequestsError
from app.core.config import get_settings
from app.core.errors import APIError
from app.reranking.exceptions import RerankerModelLoadError
from app.retrieval.service import RetrievalService
from app.schemas.search import SearchRequest, SearchResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
def search(
    request: SearchRequest,
    service: RetrievalService = Depends(get_retrieval_service),
) -> SearchResponse:
    settings = get_settings()
    # Reranking (when enabled) changes what a sensible "give me the
    # default number of results" means — a smaller, more curated default
    # than the un-reranked RRF default.
    default_top_k = settings.DEFAULT_RERANKED_TOP_K if service.reranking_enabled else settings.DEFAULT_SEARCH_TOP_K
    top_k = request.top_k or default_top_k
    if top_k > settings.MAX_SEARCH_TOP_K:
        raise APIError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "TOP_K_TOO_LARGE",
            f"top_k must not exceed {settings.MAX_SEARCH_TOP_K}",
        )

    try:
        outcome = service.search(request.query, top_k=top_k)
    except RerankerModelLoadError as exc:
        # No silent fallback to plain RRF results — a caller relying on
        # reranking must be told plainly that it didn't happen.
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, "RERANKER_MODEL_UNAVAILABLE", str(exc))
    except TooManyConcurrentRequestsError as exc:
        raise APIError(status.HTTP_429_TOO_MANY_REQUESTS, "TOO_MANY_CONCURRENT_REQUESTS", str(exc))

    # Query text is deliberately not logged (may contain sensitive
    # content) — only shape/timing/counts, which is what's useful for
    # operating this without ever touching what users searched for.
    logger.info(
        "search strategy=%s dense_available=%s lexical_available=%s reranking_enabled=%s "
        "dense_candidates=%d lexical_candidates=%d rerank_candidates=%d results=%d "
        "dense_ms=%.1f lexical_ms=%.1f fusion_ms=%.1f rerank_ms=%.1f total_ms=%.1f",
        outcome.strategy,
        outcome.dense_available,
        outcome.lexical_available,
        outcome.reranking_enabled,
        outcome.dense_candidates,
        outcome.lexical_candidates,
        outcome.rerank_candidates,
        len(outcome.results),
        outcome.timings.dense_ms,
        outcome.timings.lexical_ms,
        outcome.timings.fusion_ms,
        outcome.timings.rerank_ms,
        outcome.timings.total_ms,
    )

    return SearchResponse.from_outcome(outcome)
