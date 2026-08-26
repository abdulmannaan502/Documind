"""Lazy-loading factory for the configured Reranker.

Cached with lru_cache so the model load happens once per process, the
first time it's actually needed — never at import time or app startup.
RetrievalService calls this function directly (not via FastAPI Depends)
only when it has already decided reranking should happen for a given
request (non-empty, >1 candidates, RERANKER_ENABLED=true) — see that
module for why a plain function reference is used instead of a
Depends()-resolved instance.
"""
from functools import lru_cache

from app.core.config import get_settings
from app.reranking.base import Reranker
from app.reranking.cross_encoder import CrossEncoderReranker


@lru_cache
def get_reranker() -> Reranker:
    settings = get_settings()
    return CrossEncoderReranker(
        settings.RERANKER_MODEL,
        device=settings.RERANKER_DEVICE,
        batch_size=settings.RERANKER_BATCH_SIZE,
    )
