"""Model import registry.

SQLAlchemy only knows about a model once its module has been imported, so
that the class body runs and registers the table on ``Base.metadata``.
Importing this module (rather than each model module individually) is the
one place that must be kept up to date as new models are added — it is
what ``init_db()`` and Alembic (once introduced) rely on to "see" the full
schema.
"""
from app.db.base import Base
from app.models.document import Document, DocumentChunk, DocumentPage  # noqa: F401
from app.models.user import User  # noqa: F401

__all__ = ["Base"]
