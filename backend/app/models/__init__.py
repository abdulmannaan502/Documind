"""
SQLAlchemy ORM models.

Individual model modules are imported by app.db.base_models, which is the
single place SQLAlchemy's metadata discovery relies on. Import models
from there (or straight from their own module) — this package intentionally
avoids re-exporting them to prevent import-order surprises.
"""
