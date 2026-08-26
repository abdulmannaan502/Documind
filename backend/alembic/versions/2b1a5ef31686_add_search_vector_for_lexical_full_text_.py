"""add search vector for lexical full text search

Revision ID: 2b1a5ef31686
Revises: 5fbb4da54a91
Create Date: 2026-08-19 19:38:52.232802

Adds document_chunks.search_vector as a native PostgreSQL GENERATED
column (GENERATED ALWAYS AS (to_tsvector('english', text)) STORED),
backed by a GIN index — the standard, recommended way to do full-text
search in Postgres: the tsvector is maintained by the database itself
(never goes stale, never needs an application-level trigger), and GIN is
the index type that makes `@@` containment queries fast instead of a
sequential scan.

ADD COLUMN ... STORED computes the generated value for every existing
row as part of the same statement, so this migration is non-destructive:
running it against a database that already has documents/chunks from
Phase 2/3 populates search_vector for all of them, it does not touch any
other column, and no rows are dropped or rewritten.

Note on language: 'english' is baked into the generated expression at
DDL time — that's a property of STORED generated columns, not something
that can be swapped at query time via SEARCH_LANGUAGE. Changing the
text-search language after documents are already indexed requires a new
migration that drops and recreates this column (and re-running that
computation over every row). SEARCH_LANGUAGE (app/core/config.py) does
apply at query time, to how a user's search string is turned into a
tsquery in LexicalRetriever — see that module for the distinction.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '2b1a5ef31686'
down_revision: Union[str, Sequence[str], None] = '5fbb4da54a91'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LANGUAGE = "english"


def upgrade() -> None:
    op.execute(
        f"ALTER TABLE document_chunks "
        f"ADD COLUMN search_vector tsvector "
        f"GENERATED ALWAYS AS (to_tsvector('{_LANGUAGE}', text)) STORED"
    )
    op.execute(
        "CREATE INDEX ix_document_chunks_search_vector "
        "ON document_chunks USING gin (search_vector)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_search_vector")
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS search_vector")
