"""Add evidence_sources and verified_facts tables.

Revision ID: e7b3c9d21a4f
Revises: c4f8a2d61b90
Create Date: 2026-10-22
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7b3c9d21a4f"
down_revision: Union[str, None] = "c4f8a2d61b90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evidence_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("canonical_url", sa.String(length=500), nullable=True),
        sa.Column("publisher", sa.String(length=255), nullable=True),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("source_class", sa.String(length=50), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("authority_scope", sa.JSON(), nullable=False),
        sa.Column("content_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("terms_status", sa.String(length=50), nullable=False),
        sa.UniqueConstraint(
            "url", "content_fingerprint", name="uq_evidence_source_url_fingerprint"
        ),
        sa.CheckConstraint(
            "source_class IN ('official','reputable_secondary','community','platform')",
            name="ck_evidence_source_class",
        ),
        sa.CheckConstraint(
            "terms_status IN ('permitted','denied','unknown')",
            name="ck_evidence_source_terms_status",
        ),
    )
    op.create_index("ix_evidence_sources_id", "evidence_sources", ["id"], unique=False)

    op.create_table(
        "verified_facts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subject_type", sa.String(length=20), nullable=False),
        sa.Column("subject_id", sa.Integer(), nullable=False),
        sa.Column("fact_key", sa.String(length=100), nullable=False),
        sa.Column("value_json", sa.JSON(), nullable=False),
        sa.Column(
            "evidence_source_id",
            sa.Integer(),
            sa.ForeignKey("evidence_sources.id"),
            nullable=False,
        ),
        sa.Column(
            "effective_academic_year",
            sa.String(length=50),
            nullable=False,
            server_default="cycle_independent",
        ),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column(
            "supersedes_fact_id",
            sa.Integer(),
            sa.ForeignKey("verified_facts.id"),
            nullable=True,
        ),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "subject_type IN ('scholarship','college')",
            name="ck_verified_fact_subject_type",
        ),
        sa.CheckConstraint(
            "verification_status IN ('current','superseded','disputed','rejected')",
            name="ck_verified_fact_status",
        ),
    )
    op.create_index("ix_verified_facts_id", "verified_facts", ["id"], unique=False)
    op.create_index("verified_facts_evidence_source_id", "verified_facts", ["evidence_source_id"])
    op.create_index("verified_facts_supersedes_fact_id", "verified_facts", ["supersedes_fact_id"])
    op.create_index(
        "uq_current_verified_fact",
        "verified_facts",
        ["subject_type", "subject_id", "fact_key", "effective_academic_year"],
        unique=True,
        postgresql_where=sa.text("verification_status = 'current'"),
        sqlite_where=sa.text("verification_status = 'current'"),
    )


def downgrade() -> None:
    op.drop_index("uq_current_verified_fact", table_name="verified_facts")
    op.drop_index("verified_facts_supersedes_fact_id", table_name="verified_facts")
    op.drop_index("verified_facts_evidence_source_id", table_name="verified_facts")
    op.drop_index("ix_verified_facts_id", table_name="verified_facts")
    op.drop_table("verified_facts")
    op.drop_index("ix_evidence_sources_id", table_name="evidence_sources")
    op.drop_table("evidence_sources")
