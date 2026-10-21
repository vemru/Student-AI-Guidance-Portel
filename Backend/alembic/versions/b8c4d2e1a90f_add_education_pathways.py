"""Add education_pathways table and update verified_facts subject_type constraint.

Revision ID: b8c4d2e1a90f
Revises: e7b3c9d21a4f
Create Date: 2026-10-22
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8c4d2e1a90f"
down_revision: Union[str, None] = "e7b3c9d21a4f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Update check constraint on verified_facts to allow 'pathway'
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("ck_verified_fact_subject_type", "verified_facts", type_="check")
        op.create_check_constraint(
            "ck_verified_fact_subject_type",
            "verified_facts",
            "subject_type IN ('scholarship', 'college', 'pathway')",
        )
    elif bind.dialect.name == "sqlite":
        with op.batch_alter_table("verified_facts") as batch_op:
            batch_op.drop_constraint("ck_verified_fact_subject_type", type_="check")
            batch_op.create_check_constraint(
                "ck_verified_fact_subject_type",
                "subject_type IN ('scholarship', 'college', 'pathway')",
            )

    # 2. Create education_pathways table
    op.create_table(
        "education_pathways",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("from_level", sa.String(length=50), nullable=False),
        sa.Column("to_level", sa.String(length=50), nullable=False),
        sa.Column("branch_mapping", sa.JSON(), nullable=False),
        sa.Column("authority", sa.String(length=100), nullable=False),
        sa.Column("state", sa.String(length=100), nullable=False),
        sa.Column("requirements_json", sa.JSON(), nullable=False),
        sa.Column("effective_academic_year", sa.String(length=50), nullable=False),
        sa.Column(
            "current_fact_id",
            sa.Integer(),
            sa.ForeignKey("verified_facts.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "from_level",
            "to_level",
            "authority",
            "state",
            "effective_academic_year",
            name="uq_education_pathway_cycle",
        ),
    )
    op.create_index(
        "ix_education_pathways_id", "education_pathways", ["id"], unique=False
    )
    op.create_index(
        "ix_education_pathways_current_fact_id",
        "education_pathways",
        ["current_fact_id"],
        unique=False,
    )


def downgrade() -> None:
    # Fail closed: never silently delete pathway rows or pathway facts
    bind = op.get_bind()
    pathway_count = (
        bind.execute(sa.text("SELECT COUNT(*) FROM education_pathways")).scalar() or 0
    )
    fact_count = (
        bind.execute(
            sa.text("SELECT COUNT(*) FROM verified_facts WHERE subject_type = 'pathway'")
        ).scalar()
        or 0
    )
    if pathway_count > 0 or fact_count > 0:
        raise RuntimeError(
            f"Cannot downgrade: {pathway_count} education_pathways rows and {fact_count} "
            "pathway verified_facts exist. Downgrade will not silently delete pathway data."
        )

    op.drop_index(
        "ix_education_pathways_current_fact_id", table_name="education_pathways"
    )
    op.drop_index("ix_education_pathways_id", table_name="education_pathways")
    op.drop_table("education_pathways")

    if bind.dialect.name == "postgresql":
        op.drop_constraint("ck_verified_fact_subject_type", "verified_facts", type_="check")
        op.create_check_constraint(
            "ck_verified_fact_subject_type",
            "verified_facts",
            "subject_type IN ('scholarship', 'college')",
        )
    elif bind.dialect.name == "sqlite":
        with op.batch_alter_table("verified_facts") as batch_op:
            batch_op.drop_constraint("ck_verified_fact_subject_type", type_="check")
            batch_op.create_check_constraint(
                "ck_verified_fact_subject_type",
                "subject_type IN ('scholarship', 'college')",
            )
