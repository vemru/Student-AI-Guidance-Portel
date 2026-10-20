"""Add student_profiles and student_preferences.

Revision ID: a7c41d9e2b60
Revises: 8f3a2c1d4e5b
Create Date: 2026-10-18

Purely additive: two new tables, one row per user, both referencing users(id).
No existing table or column is touched, so upgrade/downgrade cannot lose
college, scholarship, user, or bookmark data.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7c41d9e2b60"
down_revision: Union[str, None] = "8f3a2c1d4e5b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "student_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("education_level", sa.String(length=100), nullable=True),
        sa.Column("current_branch", sa.String(length=150), nullable=True),
        sa.Column("marks_percent", sa.Float(), nullable=True),
        sa.Column("family_income", sa.Integer(), nullable=True),
        sa.Column("domicile_state", sa.String(length=100), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        # Nullable on purpose: NULL means "not stated", which eligibility must
        # treat as unknown rather than as "no".
        sa.Column("is_pwd", sa.Boolean(), nullable=True),
        sa.Column("entrance_exam_status", sa.JSON(), nullable=True),
        sa.Column("documents_available", sa.JSON(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_student_profiles_id", "student_profiles", ["id"], unique=False)
    op.create_index("ix_student_profiles_user_id", "student_profiles", ["user_id"], unique=True)

    op.create_table(
        "student_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("budget_limit", sa.Integer(), nullable=True),
        sa.Column("preferred_states", sa.JSON(), nullable=True),
        sa.Column("preferred_branches", sa.JSON(), nullable=True),
        sa.Column("career_goal", sa.String(length=255), nullable=True),
        sa.Column("hostel_required", sa.Boolean(), nullable=True),
        sa.Column("college_types", sa.JSON(), nullable=True),
        sa.Column("risk_sensitivity", sa.String(length=20), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_student_preferences_id", "student_preferences", ["id"], unique=False)
    op.create_index(
        "ix_student_preferences_user_id", "student_preferences", ["user_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_student_preferences_user_id", table_name="student_preferences")
    op.drop_index("ix_student_preferences_id", table_name="student_preferences")
    op.drop_table("student_preferences")

    op.drop_index("ix_student_profiles_user_id", table_name="student_profiles")
    op.drop_index("ix_student_profiles_id", table_name="student_profiles")
    op.drop_table("student_profiles")
