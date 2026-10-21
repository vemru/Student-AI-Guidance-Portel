"""Hermetic tests for education pathways, verified facts linking, and deterministic evaluation.

All fixtures strictly use obviously fake values (FAKE_ prefixes, marks like 11.1,
branch "Fake Branch A") so nobody mistakes them for real rules.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import models
from app.services.eligibility import EligibilityStatus
from app.services.evidence import (
    OFFICIAL_SOURCE_ALLOWLIST,
    create_pathway_with_verified_fact,
    is_official_domain_confirmed,
    record_verified_fact,
    validate_official_url,
    _is_valid_category_marks_mapping,
    _is_valid_pathway_requirements,
)
from app.services.pathway_eligibility import (
    BRANCH_VOCABULARY,
    canonical_branch,
    evaluate_pathway,
)
from app.services.student_context import StudentProfile
from scripts.load_verified_fact import main as loader_main


# --- Hermetic In-Memory Fixtures -------------------------------------------

FAKE_OFFICIAL_URL = "https://gujacpc.admissions.nic.in/eservices-diploma/"
FAKE_NOTICE_CONTENT = "FAKE_NOTICE_CONTENT_D2D_CYCLE_2026_ADMISSIONS_V1"
FAKE_AUTHORITY = "FAKE_AUTHORITY_ACPC"
FAKE_STATE = "Gujarat"
FAKE_YEAR = "2024-2025"
FAKE_BRANCH_A = "Fake Branch A"
FAKE_BRANCH_B = "Fake Branch B"
FAKE_UNRECOGNIZED_BRANCH = "Unknown Cosmic Branch 99"


@pytest.fixture
def db_session():
    """Create an isolated in-memory SQLite database for hermetic testing."""
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def fake_pathway_and_fact(db_session):
    """Hermetic pathway fixture with verified fact atomically linked."""
    requirements = {
        "min_marks_percent_by_category": {
            "default": 11.1,
            "SEBC": 10.0,
            "SC": 9.5,
            "ST": 9.0,
            "EWS": 10.0,
            "FAKE_RESERVED": 8.0,
        },
        "domicile_required": True,
    }
    branch_mapping = {
        "fake_branch_a": ["mechanical_engineering"],
        "computer_engineering": ["computer_engineering", "information_technology"],
    }

    pathway, fact = create_pathway_with_verified_fact(
        db_session,
        from_level="Diploma",
        to_level="Undergraduate",
        branch_mapping=branch_mapping,
        authority=FAKE_AUTHORITY,
        state=FAKE_STATE,
        requirements=requirements,
        effective_academic_year=FAKE_YEAR,
        url=FAKE_OFFICIAL_URL,
        content=FAKE_NOTICE_CONTENT,
        authority_scope=["pathway.*"],
        publisher="Admission Committee for Professional Courses, Gujarat",
        override_unconfirmed=True,
    )
    return pathway, fact


# --- 1. Atomic Link and Requirements Parity Tests ---------------------------

def test_pathway_row_atomic_link_and_requirements_parity(db_session, fake_pathway_and_fact):
    """Test that pathway cannot exist without verified fact and requirements match."""
    pathway, fact = fake_pathway_and_fact
    assert pathway.id is not None
    assert fact.id is not None
    assert pathway.current_fact_id == fact.id
    # Test proving that requirements_json on pathway row always equals the current fact's value
    assert pathway.requirements_json == fact.value_json["value"]


def test_supersede_updates_current_fact_id_in_same_transaction(db_session, fake_pathway_and_fact):
    """Superseding a fact updates current_fact_id and requirements_json in the same transaction."""
    pathway, old_fact = fake_pathway_and_fact
    initial_fact_id = pathway.current_fact_id

    new_requirements = {
        "min_marks_percent_by_category": {
            "default": 15.5,
            "SEBC": 12.0,
            "SC": 11.0,
            "ST": 10.5,
            "EWS": 12.0,
        },
        "domicile_required": True,
    }

    new_fact = record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.requirements",
        value=new_requirements,
        url=FAKE_OFFICIAL_URL,
        content="FAKE_REVISED_NOTICE_2026",
        authority_scope=["pathway.*"],
        academic_year=FAKE_YEAR,
    )

    db_session.refresh(pathway)
    db_session.refresh(old_fact)

    assert old_fact.verification_status == "superseded"
    assert new_fact.verification_status == "current"
    assert pathway.current_fact_id == new_fact.id
    assert pathway.current_fact_id != initial_fact_id
    assert pathway.requirements_json == new_fact.value_json["value"]
    assert pathway.requirements_json["min_marks_percent_by_category"]["default"] == 15.5


# --- 2. Engine Reads Exclusively Through current_fact_id --------------------

def test_engine_missing_fact_gives_insufficient_verified_data(db_session, fake_pathway_and_fact):
    """If pathway current_fact_id is None, engine returns insufficient_verified_data."""
    pathway, _ = fake_pathway_and_fact
    pathway.current_fact_id = None
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Fake Branch A",
        marks_percent=20.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any(c.name == "Verified Evidence" for c in result.criteria)


def test_engine_superseded_fact_gives_insufficient_verified_data(db_session, fake_pathway_and_fact):
    """If the fact linked to pathway is superseded, engine returns insufficient_verified_data."""
    pathway, fact = fake_pathway_and_fact
    fact.verification_status = "superseded"
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Fake Branch A",
        marks_percent=20.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any("not current" in c.reason for c in result.criteria)


def test_engine_expired_fact_gives_insufficient_verified_data(db_session, fake_pathway_and_fact):
    """If the fact linked to pathway has expired, engine returns insufficient_verified_data."""
    pathway, fact = fake_pathway_and_fact
    fact.effective_to = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Fake Branch A",
        marks_percent=20.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any("expired" in c.reason for c in result.criteria)


# --- 3. Per-Category Marks Mapping Validation -------------------------------

def test_category_marks_mapping_validation_valid():
    """Valid category marks dictionary passes validation."""
    valid_map = {
        "default": 11.1,
        "SEBC": 10.0,
        "SC": 9.5,
        "ST": 9.0,
        "EWS": 10.0,
        "FAKE_RESERVED": 8.0,
    }
    assert _is_valid_category_marks_mapping(valid_map) is True


def test_category_marks_mapping_validation_missing_default():
    """Mapping without 'default' key is rejected."""
    no_default = {"SEBC": 10.0, "SC": 9.5}
    assert _is_valid_category_marks_mapping(no_default) is False


def test_category_marks_mapping_validation_unknown_category_rejected():
    """Unknown category keys are strictly rejected."""
    unknown_cat = {"default": 11.1, "INVALID_RANDOM_KEY": 10.0}
    assert _is_valid_category_marks_mapping(unknown_cat) is False


def test_category_marks_mapping_validation_invalid_types_rejected():
    """Non-numeric or boolean values are strictly rejected."""
    bool_val = {"default": True, "SEBC": 10.0}
    assert _is_valid_category_marks_mapping(bool_val) is False

    str_val = {"default": "11.1", "SEBC": 10.0}
    assert _is_valid_category_marks_mapping(str_val) is False

    out_of_bounds = {"default": 105.0}
    assert _is_valid_category_marks_mapping(out_of_bounds) is False


# --- 4. Branch Vocabulary & Unrecognized Branch Handling ---------------------

def test_controlled_branch_vocabulary_resolves():
    """Controlled vocabulary maps standard branch synonyms to canonical tokens."""
    assert canonical_branch("Mechanical Engineering") == "mechanical_engineering"
    assert canonical_branch("ME") == "mechanical_engineering"
    assert canonical_branch("Computer Engineering") == "computer_engineering"
    assert canonical_branch("CSE") == "computer_engineering"
    assert canonical_branch("Information Technology") == "information_technology"
    assert canonical_branch("Civil Engineering") == "civil_engineering"
    assert canonical_branch("Fake Branch A") == "fake_branch_a"


def test_unrecognized_branch_gives_insufficient_verified_data_never_not_eligible(
    db_session, fake_pathway_and_fact
):
    """An unrecognized student branch gives INSUFFICIENT_VERIFIED_DATA, never NOT_ELIGIBLE."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch=FAKE_UNRECOGNIZED_BRANCH,
        marks_percent=25.0,  # Well above minimum
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    branch_criterion = next(c for c in result.criteria if c.name == "Branch Eligibility")
    assert branch_criterion.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "not recognized in official pathway vocabulary" in branch_criterion.reason


def test_recognized_branch_not_in_mapping_gives_not_eligible(
    db_session, fake_pathway_and_fact
):
    """A recognized branch not allowed by the pathway gives NOT_ELIGIBLE."""
    pathway, _ = fake_pathway_and_fact
    # Civil is in BRANCH_VOCABULARY, but not in fake_pathway branch_mapping
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Civil Engineering",
        marks_percent=25.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.NOT_ELIGIBLE
    branch_criterion = next(c for c in result.criteria if c.name == "Branch Eligibility")
    assert branch_criterion.status is EligibilityStatus.NOT_ELIGIBLE


def test_recognized_eligible_student_passes(db_session, fake_pathway_and_fact):
    """A student satisfying education level, branch, marks, and state passes."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Fake Branch A",
        marks_percent=12.0,  # >= 11.1 default
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.ELIGIBLE
    assert result.is_eligible is True


def test_reserved_category_marks_threshold(db_session, fake_pathway_and_fact):
    """Reserved category student is evaluated against their category threshold."""
    pathway, _ = fake_pathway_and_fact
    # Default is 11.1, SEBC is 10.0. A score of 10.5 fails default but passes SEBC!
    profile_sebc = StudentProfile(
        education_level="Diploma",
        current_branch="Fake Branch A",
        marks_percent=10.5,
        category="SEBC",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile_sebc, pathway, db=db_session)
    assert result.status is EligibilityStatus.ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.ELIGIBLE
    assert "SEBC" in marks_crit.reason

    # Under SEBC (10.0), a score of 9.8 should fail
    profile_sebc_fail = StudentProfile(
        education_level="Diploma",
        current_branch="Fake Branch A",
        marks_percent=9.8,
        category="SEBC",
        domicile_state="Gujarat",
    )
    result_fail = evaluate_pathway(profile_sebc_fail, pathway, db=db_session)
    assert result_fail.status is EligibilityStatus.NOT_ELIGIBLE


# --- 5. Loader Safety and Confirmation Checks -------------------------------

def test_loader_refuses_unconfirmed_allowlist_domain_without_override(tmp_path):
    """Loader refuses allowlisted domain marked unconfirmed unless --override-unconfirmed is passed."""
    notice_file = tmp_path / "fake_notice.txt"
    notice_file.write_text("FAKE NOTICE TEXT", encoding="utf-8")

    # gujacpc.admissions.nic.in is allowlisted but confirmed=False
    exit_code = loader_main([
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code == 3


def test_loader_dry_run_by_default(tmp_path, capsys):
    """Loader defaults to dry-run and prints only non-sensitive summary without persisting."""
    notice_file = tmp_path / "fake_notice.txt"
    notice_file.write_text("FAKE NOTICE TEXT FOR DRY RUN", encoding="utf-8")

    exit_code = loader_main([
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
        "--override-unconfirmed",
    ])
    assert exit_code == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["mode"] == "dry-run"
    assert summary["status"] == "validated_not_persisted"
    assert summary["pathway_id"] is None
    assert summary["fact_id"] is None
    assert len(summary["fingerprint_prefix"]) == 12


def test_loader_write_persists_atomically(tmp_path, capsys, monkeypatch):
    """Loader with --write flag persists atomically and outputs summary with IDs."""
    notice_file = tmp_path / "fake_notice.txt"
    notice_file.write_text("FAKE NOTICE TEXT FOR WRITE", encoding="utf-8")

    # Hermetic memory database
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

    # We must initialize tables on the target memory database first
    from app.db import models
    engine = create_engine("sqlite:///:memory:")
    # Instead of in-memory engine which is connection-scoped, use a file in tmp_path
    db_file = tmp_path / "scratch_loader.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    engine = create_engine(db_url)
    models.Base.metadata.create_all(engine)
    engine.dispose()

    exit_code = loader_main([
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
        "--override-unconfirmed",
        "--write",
    ])
    assert exit_code == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["mode"] == "write"
    assert summary["status"] == "persisted"
    assert summary["pathway_id"] is not None
    assert summary["fact_id"] is not None
    assert len(summary["fingerprint_prefix"]) == 12


def test_migration_downgrade_fails_closed_when_data_exists(db_session, fake_pathway_and_fact):
    """Migration downgrade must raise RuntimeError if pathway rows or facts exist."""
    import importlib.util
    migration_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "b8c4d2e1a90f_add_education_pathways.py"
    spec = importlib.util.spec_from_file_location("migration_b8c4d2e1a90f", migration_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class MockOp:
        @staticmethod
        def get_bind():
            return db_session.connection()

    # Monkeypatch alembic.op inside the loaded migration module
    mod.op = MockOp()

    with pytest.raises(RuntimeError, match="Cannot downgrade"):
        mod.downgrade()
