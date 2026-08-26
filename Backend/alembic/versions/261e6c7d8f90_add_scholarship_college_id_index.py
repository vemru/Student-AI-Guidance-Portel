"""Add an index for college scholarship lookups.

Revision ID: 261e6c7d8f90
Revises: 156cd03f8e55
Create Date: 2026-08-25

"""

from typing import Sequence, Union

from alembic import op


revision: str = "261e6c7d8f90"
down_revision: Union[str, None] = "156cd03f8e55"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        op.f("ix_scholarships_college_id"),
        "scholarships",
        ["college_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_scholarships_college_id"), table_name="scholarships")
