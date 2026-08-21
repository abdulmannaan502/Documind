"""SQLAlchemy engine, session factory, and FastAPI dependency.

Uses the classic (sync) SQLAlchemy 2.x API with psycopg2 — simple, well
understood, and sufficient for a web app at this stage. Async SQLAlchemy
can be introduced later if profiling shows the sync engine is a
bottleneck; adopting it now would add complexity (async drivers, async
session lifecycles) with no current benefit.
"""
import logging
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

# Pool sizing appropriate for a single-process web app; not tuned for
# high-concurrency production loads yet.
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_recycle=1800,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session and closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables that don't exist yet. Local-development convenience only."""
    from app.db.base_models import Base

    Base.metadata.create_all(bind=engine)
    logger.info("Database tables ensured (create_all).")


def dispose_engine() -> None:
    """Dispose of the connection pool. Called on application shutdown."""
    engine.dispose()
