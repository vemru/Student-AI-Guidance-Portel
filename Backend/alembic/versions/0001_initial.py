"""initial tables

Revision ID: 0001
Revises:
Create Date: 2026-08-15

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "colleges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("courses_offered", sa.String(length=255), nullable=True),
        sa.Column("is_recognized", sa.Boolean(), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
    )
    op.create_index(op.f("ix_colleges_id"), "colleges", ["id"], unique=False)

    op.create_table(
        "scholarships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("provider", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("education_level", sa.String(length=100), nullable=False),
        sa.Column("min_marks_percent", sa.Float(), nullable=True),
        sa.Column("max_family_income", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("pwd_only", sa.Boolean(), nullable=True),
        sa.Column("amount", sa.String(length=100), nullable=True),
        sa.Column("deadline", sa.String(length=50), nullable=True),
        sa.Column("apply_link", sa.String(length=500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
    )
    op.create_index(op.f("ix_scholarships_id"), "scholarships", ["id"], unique=False)

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("is_superuser", sa.Boolean(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_users_id"), table_name="users")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")

    op.drop_index(op.f("ix_scholarships_id"), table_name="scholarships")
    op.drop_table("scholarships")

    op.drop_index(op.f("ix_colleges_id"), table_name="colleges")
    op.drop_table("colleges")
