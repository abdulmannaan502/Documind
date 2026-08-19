"""Health check endpoint(s)."""
from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict:
    """Liveness probe. Returns 200 with a static payload if the process is up.

    Intentionally has no dependencies on the database, cache, or vector
    store yet — those readiness checks will be added as those integrations
    are implemented in later phases.
    """
    return {"status": "healthy"}
