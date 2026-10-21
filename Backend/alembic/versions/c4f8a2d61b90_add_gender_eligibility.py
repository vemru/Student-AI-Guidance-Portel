"""Add gender eligibility fields and backfill Pragati.

Revision ID: c4f8a2d61b90
Revises: a7c41d9e2b60
Create Date: 2026-10-21

Purely additive: one nullable ``scholarships.gender_eligibility`` column and
one nullable ``student_profiles.gender`` column. NULL means "open to all" for
a scholarship and "not stated" for a student, never a permissive default.
The single backfill marks the existing AICTE Pragati scheme as female-only;
no other row is updated.

Downgrade removes only the two new columns. Data in existing columns is not
touched, so the change is reversible without losing the pre-existing rows.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4f8a2d61b90"
down_revision: Union[str, None] = "a7c41d9e2b60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "scholarships",
        sa.Column("gender_eligibility", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "student_profiles",
        sa.Column("gender", sa.String(length=20), nullable=True),
    )
    # The seed skips existing data, so current databases need this one-row
    # backfill. The title is unique in the seeded dataset; the NULL guard keeps
    # the statement idempotent if it is ever re-run.
    op.execute(
        sa.text(
            "UPDATE scholarships "
            "SET gender_eligibility = 'female' "
            "WHERE title = 'AICTE Pragati Scholarship Scheme for Girls' "
            "AND gender_eligibility IS NULL"
        )
    )


def downgrade() -> None:
    op.drop_column("student_profiles", "gender")
    op.drop_column("scholarships", "gender_eligibility")
