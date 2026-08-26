"""Lazy-loading factory for the configured GenerationProvider.

Cached with lru_cache so the provider is constructed once per process,
the first time it's actually needed. RAGService calls this function
directly (not via FastAPI Depends), and only when it has already
decided generation should happen — i.e. never for a zero-context
"no relevant information found" answer, exactly mirroring how the
Phase 5 reranker factory is only invoked once reranking is actually
going to happen.
"""
from functools import lru_cache

from app.core.config import get_settings
from app.generation.base import GenerationProvider
from app.generation.provider import OpenAIGenerationProvider


@lru_cache
def get_generation_provider() -> GenerationProvider:
    settings = get_settings()
    return OpenAIGenerationProvider(
        settings.GENERATION_MODEL,
        api_key=settings.OPENAI_API_KEY,
        temperature=settings.GENERATION_TEMPERATURE,
        max_tokens=settings.GENERATION_MAX_TOKENS,
        timeout_seconds=settings.GENERATION_TIMEOUT_SECONDS,
    )
