"""CLI entrypoint for quickly standing up a schema: create_all(), no history.

Usage:
    python -m app.db.init_db

As of Phase 3, Alembic (`alembic upgrade head`) is the authoritative way
to create/evolve the schema — it's the only mechanism that produces a
reversible, ordered migration history, and the only one that should ever
touch a staging/production database. This script remains only as a fast
path for a disposable local or test database (e.g. spinning up a fresh
SQLite/Postgres instance for a one-off check) where migration history
doesn't matter and you just want the current tables to exist.
"""
from app.db.database import init_db

if __name__ == "__main__":
    init_db()
