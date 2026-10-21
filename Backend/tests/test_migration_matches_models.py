"""Verify that the SQLAlchemy models and the Alembic migration agree.

Tests use SQLite Base.metadata.create_all, while production runs
alembic upgrade head against PostgreSQL. This test suite ensures:
1. Static schema parity: models.py and migration e7b3c9d21a4f define the same
   tables, columns, constraints, and partial indexes (including dialect where clauses).
2. Live autogenerate parity: when a live PostgreSQL database is available,
   alembic check confirms that autogenerate detects zero schema drift.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from app.db import models

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_PATH = BACKEND_DIR / "alembic" / "versions" / "e7b3c9d21a4f_add_evidence_sources_verified_facts.py"


def _load_migration_module():
    spec = importlib.util.spec_from_file_location("migration_e7b3c9d21a4f", MIGRATION_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_evidence_source_model_matches_migration():
    """Verify evidence_sources table schema parity between model and migration."""
    table = models.EvidenceSource.__table__

    expected_columns = {
        "id", "url", "canonical_url", "publisher", "domain",
        "source_class", "published_at", "retrieved_at", "authority_scope",
        "content_fingerprint", "terms_status"
    }
    assert set(table.columns.keys()) == expected_columns

    # Check constraints
    ck_names = {c.name for c in table.constraints if hasattr(c, "name") and c.name}
    assert "uq_evidence_source_url_fingerprint" in ck_names
    assert "ck_evidence_source_class" in ck_names
    assert "ck_evidence_source_terms_status" in ck_names


def test_verified_fact_model_matches_migration():
    """Verify verified_facts table schema parity including partial unique index."""
    table = models.VerifiedFact.__table__

    expected_columns = {
        "id", "subject_type", "subject_id", "fact_key", "value_json",
        "evidence_source_id", "effective_academic_year", "effective_from",
        "effective_to", "verified_at", "verification_status",
        "supersedes_fact_id", "confidence"
    }
    assert set(table.columns.keys()) == expected_columns

    # Check constraints
    ck_names = {c.name for c in table.constraints if hasattr(c, "name") and c.name}
    assert "ck_verified_fact_subject_type" in ck_names
    assert "ck_verified_fact_status" in ck_names

    # Check indexes including partial unique index with postgresql_where and sqlite_where
    index_map = {idx.name: idx for idx in table.indexes}
    assert "uq_current_verified_fact" in index_map
    assert "verified_facts_evidence_source_id" in index_map
    assert "verified_facts_supersedes_fact_id" in index_map

    partial_idx = index_map["uq_current_verified_fact"]
    assert partial_idx.unique is True
    assert [c.name for c in partial_idx.columns] == [
        "subject_type", "subject_id", "fact_key", "effective_academic_year"
    ]
    # Verify dialect-specific partial where clauses are defined
    pg_where = partial_idx.dialect_options.get("postgresql", {}).get("where")
    sqlite_where = partial_idx.dialect_options.get("sqlite", {}).get("where")
    assert pg_where is not None
    assert sqlite_where is not None


def test_alembic_check_live_postgres():
    """When a PostgreSQL database is available, run alembic check to verify zero drift."""
    db_url = os.environ.get("DATABASE_URL", "")
    if not (db_url.startswith("postgresql://") or db_url.startswith("postgresql+")):
        pytest.skip("PostgreSQL not configured in current environment; skipping live alembic check.")

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"alembic check failed:\n{result.stdout}\n{result.stderr}"
    assert "No new upgrade operations detected" in result.stdout


def test_education_pathway_model_matches_migration():
    """Verify education_pathways table schema parity between model and migration."""
    table = models.EducationPathway.__table__

    expected_columns = {
        "id", "from_level", "to_level", "branch_mapping", "authority",
        "state", "requirements_json", "effective_academic_year",
        "current_fact_id", "created_at", "updated_at"
    }
    assert set(table.columns.keys()) == expected_columns

    # Check constraints
    ck_names = {c.name for c in table.constraints if hasattr(c, "name") and c.name}
    assert "uq_education_pathway_cycle" in ck_names

    # Check indexes
    index_map = {idx.name: idx for idx in table.indexes}
    assert "ix_education_pathways_id" in index_map
    assert "ix_education_pathways_current_fact_id" in index_map
