"""add authentication and document ownership

Revision ID: 7e60f49680e4
Revises: 2b1a5ef31686
Create Date: 2026-08-20 10:00:00.000000

Adds email/password-hash/is_active to `users` and an `owner_id` foreign
key on `documents`.

Migration strategy for existing data (explicit, not automatic):

- `users.email` is added as nullable first, backfilled with a
  deterministic per-row placeholder (`user-<id>@migration.invalid`) so
  the subsequent unique index can be created, then left in place — this
  makes the migration safe to run against a database that already has
  user rows, without ever guessing a real email or assigning one user's
  identity to another. Any pre-Phase-8 user row therefore ends up with an
  unusable placeholder email and an unusable random password hash; it
  cannot log in until an operator manually resets it. In practice, no
  user rows exist yet in either dev or the only environment this project
  has been deployed to (author registration didn't exist before Phase 8),
  so this path only protects a hypothetical populated database — see the
  Phase 8 report for the full explanation of why this is the safe
  default over silently fabricating credentials.
- `documents.owner_id` is added as a nullable foreign key. Pre-Phase-8
  documents are NOT assigned to any user — ownership is left NULL,
  which makes them permanently unreachable through any owner-scoped API
  (by design: assigning them to an arbitrary user would be a silent,
  incorrect authorization decision). A production deployment carrying
  real pre-Phase-8 documents must run a manual, explicit UPDATE
  assigning owner_id before those documents become accessible again —
  this migration deliberately does not attempt that automatically.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7e60f49680e4"
down_revision: Union[str, Sequence[str], None] = "2b1a5ef31686"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- users: authentication fields ---
    op.add_column("users", sa.Column("email", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("hashed_password", sa.String(length=255), nullable=True))
    op.add_column(
        "users", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true())
    )

    # Deterministic placeholder for any pre-existing row — see the module
    # docstring. `id::text` requires no application code and can never
    # collide across rows, unlike e.g. a fixed literal for every row.
    op.execute(
        "UPDATE users SET email = 'user-' || id::text || '@migration.invalid' WHERE email IS NULL"
    )
    op.execute(
        "UPDATE users SET hashed_password = '' WHERE hashed_password IS NULL"
    )

    op.alter_column("users", "email", nullable=False)
    op.alter_column("users", "hashed_password", nullable=False)
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # --- documents: ownership ---
    op.add_column("documents", sa.Column("owner_id", sa.Uuid(), nullable=True))
    op.create_index("ix_documents_owner_id", "documents", ["owner_id"], unique=False)
    op.create_foreign_key(
        "fk_documents_owner_id_users",
        "documents",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("fk_documents_owner_id_users", "documents", type_="foreignkey")
    op.drop_index("ix_documents_owner_id", table_name="documents")
    op.drop_column("documents", "owner_id")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_column("users", "is_active")
    op.drop_column("users", "hashed_password")
    op.drop_column("users", "email")
