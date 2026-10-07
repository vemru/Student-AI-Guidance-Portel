"""Add embedding columns for semantic search.

Revision ID: 8f3a2c1d4e5b
Revises: 5c7d2e9a1b3f
Create Date: 2026-10-07

Stores Nemotron Embed vectors as JSON (SQLite + Postgres compatible,
no pgvector needed at this scale). ~21KB/row at 1024 dims.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8f3a2c1d4e5b"
down_revision: Union[str, None] = "5c7d2e9a1b3f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("scholarships", sa.Column("embedding", sa.JSON(), nullable=True))
    op.add_column(
        "scholarships", sa.Column("embedding_updated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("colleges", sa.Column("embedding", sa.JSON(), nullable=True))
    op.add_column(
        "colleges", sa.Column("embedding_updated_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("colleges", "embedding_updated_at")
    op.drop_column("colleges", "embedding")
    op.drop_column("scholarships", "embedding_updated_at")
    op.drop_column("scholarships", "embedding")
