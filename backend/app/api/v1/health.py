"""Health and readiness endpoints."""
import logging

from fastapi import APIRouter, Depends, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import APIError
from app.db.database import get_db
from app.services.vectorstore.base import VectorStore
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.factory import get_vector_store

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
def health_check() -> dict:
    """Liveness probe. Returns 200 if the process is up.

    Intentionally has no dependency on the database, vector store, or any
    ML model — those checks belong to /ready. Must stay fast and side-
    effect-free.
    """
    return {"status": "healthy"}


@router.get("/ready")
def readiness_check(
    db: Session = Depends(get_db),
    vector_store: VectorStore = Depends(get_vector_store),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Readiness probe.

    Checks the infrastructure this application cannot function without —
    PostgreSQL and Qdrant — with cheap connectivity calls only. Never
    loads the embedding or reranker model (that's several hundred ms to
    tens of seconds — see Phase 3/5 reports — and would make every
    readiness check pay that cost). Never calls OpenAI: generation is
    reported as configuration only, since the application must still be
    able to start and serve /search even if OpenAI has no quota.
    """
    failures: dict[str, str] = {}

    try:
        db.execute(text("SELECT 1"))
        database_status = "connected"
    except SQLAlchemyError:
        logger.exception("Readiness check failed: database unreachable")
        database_status = "unavailable"
        failures["database"] = "unavailable"

    try:
        vector_store.count()
        vector_store_status = "connected"
    except VectorStoreUnavailableError:
        logger.error("Readiness check failed: vector store unreachable")
        vector_store_status = "unavailable"
        failures["vector_store"] = "unavailable"

    body = {
        "status": "ready" if not failures else "not_ready",
        "database": database_status,
        "vector_store": vector_store_status,
        # Informational only — never gates readiness. Loading the actual
        # model would be expensive and OpenAI having no quota must not
        # stop the application from starting (see module docstring).
        "embedding": {"configured_model": settings.EMBEDDING_MODEL},
        "generation": {
            "enabled": settings.GENERATION_ENABLED,
            "configured": bool(settings.OPENAI_API_KEY),
        },
    }

    if failures:
        raise APIError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "NOT_READY",
            f"Not ready: {', '.join(sorted(failures))} unavailable",
            details=body,
        )

    return body
