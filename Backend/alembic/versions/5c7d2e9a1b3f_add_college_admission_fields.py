"""Add college admission fields (used by seed data).

Revision ID: 5c7d2e9a1b3f
Revises: 261e6c7d8f90
Create Date: 2026-09-24

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5c7d2e9a1b3f"
down_revision: Union[str, None] = "261e6c7d8f90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("colleges", sa.Column("entrance_exams", sa.String(length=255), nullable=True))
    op.add_column("colleges", sa.Column("lateral_entry", sa.Boolean(), nullable=True))
    op.add_column("colleges", sa.Column("eligibility_notes", sa.Text(), nullable=True))
    op.add_column("colleges", sa.Column("admission_url", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("colleges", "admission_url")
    op.drop_column("colleges", "eligibility_notes")
    op.drop_column("colleges", "lateral_entry")
    op.drop_column("colleges", "entrance_exams")
