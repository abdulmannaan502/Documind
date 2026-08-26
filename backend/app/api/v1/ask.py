"""RAG question-answering API.

Thin by design — all retrieval/context/prompt/generation logic lives in
app.generation.service.RAGService (which itself delegates retrieval to
app.retrieval.service.RetrievalService, never duplicating it). This
route only validates the request, resolves top_k, translates outcomes
and failures to JSON, and logs shape/timing — never the query text, the
answer, or document content.
"""
import logging

from fastapi import APIRouter, Depends, status

from app.api.deps import get_rag_service
from app.core.concurrency import TooManyConcurrentRequestsError
from app.core.config import get_settings
from app.core.errors import APIError
from app.generation.exceptions import (
    GenerationAuthenticationError,
    GenerationDisabledError,
    GenerationProviderError,
    GenerationRateLimitError,
    GenerationResponseError,
    GenerationTimeoutError,
)
from app.generation.service import RAGService
from app.reranking.exceptions import RerankerModelLoadError
from app.schemas.ask import AskRequest, AskResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ask"])


@router.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest,
    service: RAGService = Depends(get_rag_service),
) -> AskResponse:
    settings = get_settings()
    top_k = request.top_k or settings.GENERATION_CONTEXT_K
    if top_k > settings.MAX_SEARCH_TOP_K:
        raise APIError(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "TOP_K_TOO_LARGE",
            f"top_k must not exceed {settings.MAX_SEARCH_TOP_K}",
        )

    try:
        outcome = service.ask(request.query, top_k=top_k)
    except GenerationDisabledError as exc:
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, "GENERATION_DISABLED", str(exc))
    except GenerationAuthenticationError as exc:
        # A bad/missing API key is a configuration problem on our side,
        # not an upstream failure — 503, same category as
        # EmbeddingModelLoadError/RerankerModelLoadError.
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, "GENERATION_PROVIDER_UNAVAILABLE", str(exc))
    except GenerationRateLimitError as exc:
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, "GENERATION_RATE_LIMITED", str(exc))
    except GenerationTimeoutError as exc:
        raise APIError(status.HTTP_502_BAD_GATEWAY, "GENERATION_TIMEOUT", str(exc))
    except GenerationResponseError as exc:
        raise APIError(status.HTTP_502_BAD_GATEWAY, "GENERATION_INVALID_RESPONSE", str(exc))
    except GenerationProviderError as exc:
        # Must stay last — every other Generation*Error above is also a
        # GenerationProviderError and needs to be matched first.
        raise APIError(status.HTTP_502_BAD_GATEWAY, "GENERATION_PROVIDER_ERROR", str(exc))
    except RerankerModelLoadError as exc:
        # Can surface here too: RAGService's retrieval step goes through
        # the same RetrievalService used by /search.
        raise APIError(status.HTTP_503_SERVICE_UNAVAILABLE, "RERANKER_MODEL_UNAVAILABLE", str(exc))
    except TooManyConcurrentRequestsError as exc:
        raise APIError(status.HTTP_429_TOO_MANY_REQUESTS, "TOO_MANY_CONCURRENT_REQUESTS", str(exc))

    # Neither the query nor the generated answer/document content is
    # logged — only shape, counts, timings, model name, and token counts
    # (when the provider actually reports them).
    generation_model = outcome.generation.model_name if outcome.generation else None
    total_tokens = outcome.generation.total_tokens if outcome.generation else None
    logger.info(
        "ask query_len=%d citations=%d retrieval_strategy=%s context_truncated=%s "
        "generation_model=%s total_tokens=%s "
        "retrieval_ms=%.1f context_ms=%.1f generation_ms=%.1f total_ms=%.1f",
        len(request.query),
        len(outcome.context.entries),
        outcome.search_outcome.strategy,
        outcome.context.truncated,
        generation_model,
        total_tokens,
        outcome.timings.retrieval_ms,
        outcome.timings.context_ms,
        outcome.timings.generation_ms,
        outcome.timings.total_ms,
    )

    return AskResponse.from_outcome(outcome)
