"""Hermetic tests for education pathways, verified facts linking, and deterministic evaluation.

All fixtures strictly adhere to controlled vocabularies and multi-fact architecture
(admission.rules + admission.marks).
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import models
from app.services import counsellor
from app.services.eligibility import CONTROLLED_CATEGORY_VOCABULARY, EligibilityStatus
from app.services.evidence import (
    ACPC_S3WAAS_TENANT_PREFIX,
    OFFICIAL_SOURCE_ALLOWLIST,
    S3WAAS_CDN_HOST,
    ALLOWED_ADMISSION_RULES_KEYS,
    ALLOWED_ADMISSION_MARKS_KEYS,
    CYCLE_INDEPENDENT,
    create_pathway_with_verified_fact,
    fingerprint_content,
    is_official_domain_confirmed,
    record_verified_fact,
    validate_official_url,
    _is_valid_branch_mapping,
    _is_valid_admission_rules,
    _is_valid_admission_marks,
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
FAKE_UNCONFIRMED_URL = "https://scholarships.gov.in/fake-notice"
FAKE_ACPC_URL = "https://acpc.gujarat.gov.in/assets/uploads/media-uploader/notice.pdf"
FAKE_GTU_URL = "https://gtu.ac.in/fake-notice"
FAKE_NOTICE_CONTENT = b"FAKE_NOTICE_CONTENT_D2D_CYCLE_2026_ADMISSIONS_V1"
FAKE_AUTHORITY = "ACPC"
FAKE_STATE = "Gujarat"
FAKE_YEAR = "2026-2027"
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
    """Hermetic pathway fixture with verified rules and marks facts atomically created."""
    rules_payload = {
        "branch_mapping": {
            "mechanical_engineering": ["mechanical_engineering"],
            "computer_engineering": ["computer_engineering", "information_technology"],
        },
        "entry_semester": 3,
        "reserved_categories": ["SC", "ST", "SEBC", "EWS"],
    }
    marks_payload = {
        "min_marks_percent_default": 45.0,
        "min_marks_percent_reserved": 40.0,
    }
    pathway, rules_fact = create_pathway_with_verified_fact(
        db_session,
        from_level="Diploma",
        to_level="Undergraduate",
        branch_mapping=rules_payload["branch_mapping"],
        authority=FAKE_AUTHORITY,
        state=FAKE_STATE,
        requirements=rules_payload,
        effective_academic_year=FAKE_YEAR,
        url=FAKE_OFFICIAL_URL,
        content=FAKE_NOTICE_CONTENT,
        fact_key="admission.rules",
        authority_scope=["pathway.admission.rules"],
        publisher="Admission Committee for Professional Courses, Gujarat",
        override_unconfirmed=True,
    )
    marks_fact = record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.marks",
        value=marks_payload,
        url=FAKE_OFFICIAL_URL,
        content=FAKE_NOTICE_CONTENT,
        authority_scope=["pathway.admission.marks"],
        publisher="Admission Committee for Professional Courses, Gujarat",
        academic_year=FAKE_YEAR,
    )
    db_session.refresh(pathway)
    return pathway, rules_fact


# --- 1. Allowlist Confirmation Status & Security Tests ----------------------

def test_allowlist_domain_confirmed_statuses():
    """Verify official allowlist confirmation flags per specification."""
    assert is_official_domain_confirmed("scholarships.gov.in") is False
    assert is_official_domain_confirmed("acpc.gujarat.gov.in") is True
    assert is_official_domain_confirmed("gujacpc.admissions.nic.in") is True
    assert is_official_domain_confirmed("gtu.ac.in") is False
    assert is_official_domain_confirmed("aicte-india.org") is False
    assert is_official_domain_confirmed("digitalgujarat.gov.in") is False
    assert is_official_domain_confirmed("jacpcldce.ac.in") is False


def test_s3waas_allowlist_full_path_prefix_and_security_checks():
    """cdnbbsr.s3waas.gov.in requires host + full ACPC tenant prefix, rejecting traversals and lookalikes."""
    valid_s3_url = f"https://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}uploads/notice.pdf"
    assert validate_official_url(valid_s3_url) == valid_s3_url
    assert is_official_domain_confirmed(valid_s3_url) is True

    # Bare domain without tenant prefix is not confirmed
    assert is_official_domain_confirmed("cdnbbsr.s3waas.gov.in") is False
    with pytest.raises(ValueError, match="tenant prefix"):
        validate_official_url("https://cdnbbsr.s3waas.gov.in/")

    # Lookalike prefix is rejected
    lookalike_url = f"https://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX[:-1]}_lookalike/notice.pdf"
    with pytest.raises(ValueError, match="tenant prefix"):
        validate_official_url(lookalike_url)
    assert is_official_domain_confirmed(lookalike_url) is False

    # Other tenant prefix is rejected
    other_tenant = "https://cdnbbsr.s3waas.gov.in/s3differenttenant12345/notice.pdf"
    with pytest.raises(ValueError, match="tenant prefix"):
        validate_official_url(other_tenant)
    assert is_official_domain_confirmed(other_tenant) is False

    # Path traversal '..' rejected
    traversal_url = f"https://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}../escape.pdf"
    with pytest.raises(ValueError, match="traversal"):
        validate_official_url(traversal_url)

    # Percent-encoded path traversal '%2e%2e' rejected
    encoded_traversal_url = f"https://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}%2e%2e/escape.pdf"
    with pytest.raises(ValueError, match="Percent-encoded"):
        validate_official_url(encoded_traversal_url)

    # Consecutive slashes '//' rejected
    double_slash_url = f"https://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}//escape.pdf"
    with pytest.raises(ValueError, match="consecutive slashes"):
        validate_official_url(double_slash_url)

    # Percent-encoded consecutive slashes '%2f%2f' rejected
    encoded_slash_url = f"https://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}%2f%2fescape.pdf"
    with pytest.raises(ValueError, match="Percent-encoded"):
        validate_official_url(encoded_slash_url)

    # Userinfo rejected
    userinfo_url = f"https://user:pass@cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}notice.pdf"
    with pytest.raises(ValueError, match="credentials"):
        validate_official_url(userinfo_url)

    # Non-https rejected
    http_url = f"http://cdnbbsr.s3waas.gov.in{ACPC_S3WAAS_TENANT_PREFIX}notice.pdf"
    with pytest.raises(ValueError, match="https"):
        validate_official_url(http_url)


# --- 2. Multi-Fact Linking, Null current_fact_id, and Merge Tests ----------

def test_pathway_row_atomic_link_and_requirements_parity(db_session, fake_pathway_and_fact):
    """Test that pathway leaves current_fact_id NULL and requirements_json equals merged facts."""
    pathway, rules_fact = fake_pathway_and_fact
    assert pathway.id is not None
    assert rules_fact.id is not None
    # current_fact_id is deprecated and stays NULL
    assert pathway.current_fact_id is None
    # requirements_json equals {**rules_fact, **marks_fact}
    assert pathway.requirements_json == {
        "branch_mapping": {
            "mechanical_engineering": ["mechanical_engineering"],
            "computer_engineering": ["computer_engineering", "information_technology"],
        },
        "entry_semester": 3,
        "reserved_categories": ["SC", "ST", "SEBC", "EWS"],
        "min_marks_percent_default": 45.0,
        "min_marks_percent_reserved": 40.0,
    }
    assert pathway.branch_mapping == rules_fact.value_json["value"]["branch_mapping"]


def test_supersede_updates_requirements_json_in_same_transaction(db_session, fake_pathway_and_fact):
    """Superseding a fact updates requirements_json and branch_mapping projection without writing current_fact_id."""
    pathway, old_rules_fact = fake_pathway_and_fact

    new_rules = {
        "branch_mapping": "any",
        "entry_semester": 3,
        "reserved_categories": ["SC", "ST", "SEBC"],
    }

    new_fact = record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.rules",
        value=new_rules,
        url=FAKE_OFFICIAL_URL,
        content=b"FAKE_REVISED_RULES_RAW_BYTES",
        authority_scope=["pathway.admission.rules"],
        academic_year=FAKE_YEAR,
    )

    db_session.refresh(pathway)
    db_session.refresh(old_rules_fact)

    assert old_rules_fact.verification_status == "superseded"
    assert new_fact.verification_status == "current"
    assert pathway.current_fact_id is None
    assert pathway.requirements_json["branch_mapping"] == "any"
    assert pathway.requirements_json["min_marks_percent_default"] == 45.0
    assert pathway.branch_mapping == "any"


def test_resolve_pathway_facts_prefers_exact_cycle_over_cycle_independent(db_session):
    """resolve_pathway_facts prefers exact-cycle fact over cycle_independent for the same fact_key."""
    from app.services.evidence import resolve_pathway_facts

    rules_independent = {
        "branch_mapping": "any",
        "entry_semester": 3,
    }
    pathway, ind_fact = create_pathway_with_verified_fact(
        db_session,
        from_level="Diploma",
        to_level="Undergraduate",
        branch_mapping="any",
        authority="ACPC",
        state="Gujarat",
        requirements=rules_independent,
        effective_academic_year="cycle_independent",
        pathway_academic_year="2026-2027",
        url=FAKE_OFFICIAL_URL,
        content=b"RULES_INDEPENDENT",
        fact_key="admission.rules",
        authority_scope=["pathway.admission.rules"],
        publisher="ACPC",
        override_unconfirmed=True,
    )

    # Initially resolves cycle_independent fact
    resolved_1 = resolve_pathway_facts(db_session, pathway, "2026-2027")
    assert resolved_1.rules_fact is not None
    assert resolved_1.rules_fact.id == ind_fact.id

    # Now add an exact-cycle fact for 2026-2027
    rules_exact = {
        "branch_mapping": {"mechanical_engineering": ["mechanical_engineering"]},
        "entry_semester": 3,
    }
    exact_fact = record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.rules",
        value=rules_exact,
        url=FAKE_OFFICIAL_URL,
        content=b"RULES_EXACT_2026",
        authority_scope=["pathway.admission.rules"],
        academic_year="2026-2027",
    )

    # Must prefer exact_fact over ind_fact
    resolved_2 = resolve_pathway_facts(db_session, pathway, "2026-2027")
    assert resolved_2.rules_fact is not None
    assert resolved_2.rules_fact.id == exact_fact.id
    assert resolved_2.rules_fact.effective_academic_year == "2026-2027"


def test_evaluate_pathway_reads_branch_eligibility_only_from_fact_never_table_column(
    db_session, fake_pathway_and_fact
):
    """evaluate_pathway reads branch eligibility strictly from fact, ignoring mutated table column."""
    pathway, _ = fake_pathway_and_fact

    # The verified fact admits mechanical_engineering
    # Mutate the table column to a restrictive unrelated mapping
    pathway.branch_mapping = {"civil_engineering": ["civil_engineering"]}
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=50.0,
        category="General",
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    branch_crit = next(c for c in result.criteria if c.name == "Branch Eligibility")
    assert branch_crit.status is EligibilityStatus.ELIGIBLE


def test_evaluate_pathway_supports_explicit_any_branch_mapping(db_session, fake_pathway_and_fact):
    """Fact with branch_mapping='any' allows any recognized discipline."""
    pathway, _ = fake_pathway_and_fact

    new_rules = {
        "branch_mapping": "any",
        "entry_semester": 3,
    }
    record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.rules",
        value=new_rules,
        url=FAKE_OFFICIAL_URL,
        content=b"FAKE_NOTICE_ANY_BRANCH",
        authority_scope=["pathway.admission.rules"],
        academic_year=FAKE_YEAR,
    )
    db_session.refresh(pathway)

    prof_mech = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=50.0,
        category="General",
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    res_mech = evaluate_pathway(prof_mech, pathway, db=db_session)
    b_crit = next(c for c in res_mech.criteria if c.name == "Branch Eligibility")
    assert b_crit.status is EligibilityStatus.ELIGIBLE
    assert "any discipline" in b_crit.reason

    prof_unrec = StudentProfile(
        education_level="Diploma",
        current_branch=FAKE_UNRECOGNIZED_BRANCH,
        marks_percent=50.0,
        category="General",
        domicile_state="Gujarat",
    )
    res_unrec = evaluate_pathway(prof_unrec, pathway, db=db_session)
    b_unrec = next(c for c in res_unrec.criteria if c.name == "Branch Eligibility")
    assert b_unrec.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


# --- 3. Key and Schema Validators Tests -------------------------------------

def test_admission_rules_validator_keys():
    """_is_valid_admission_rules rejects unknown keys and requires branch_mapping."""
    valid_rules = {
        "branch_mapping": "any",
        "requires_entrance_exam": True,
        "accepted_entrance_exams": ["DDCET"],
        "entry_semester": 3,
        "reserved_categories": ["SC", "ST", "SEBC", "EWS"],
    }
    assert _is_valid_admission_rules(valid_rules) is True

    # Unknown key rejected
    invalid_rules = dict(valid_rules, unknown_custom_field=123)
    assert _is_valid_admission_rules(invalid_rules) is False

    # Missing core key branch_mapping
    missing_core = {
        "requires_entrance_exam": True,
        "accepted_entrance_exams": ["DDCET"],
    }
    assert _is_valid_admission_rules(missing_core) is False


def test_admission_marks_validator_keys():
    """_is_valid_admission_marks requires min_marks_percent_default and reserved (reserved <= default)."""
    valid_marks = {
        "min_marks_percent_default": 45.0,
        "min_marks_percent_reserved": 40.0,
    }
    assert _is_valid_admission_marks(valid_marks) is True

    # Reserved > default is rejected
    inverted_marks = {
        "min_marks_percent_default": 40.0,
        "min_marks_percent_reserved": 45.0,
    }
    assert _is_valid_admission_marks(inverted_marks) is False

    # Unknown key rejected
    invalid_marks = dict(valid_marks, random_key="invalid")
    assert _is_valid_admission_marks(invalid_marks) is False

    # Old 'default' key alone is rejected
    old_default = {
        "default": 45.0,
        "min_marks_percent_reserved": 40.0,
    }
    assert _is_valid_admission_marks(old_default) is False


# --- 4. Marks Logic Boundary Cases & Decision Paths (Item 11) --------------

def test_boundary_marks_exactly_45_general_passes_marks(db_session, fake_pathway_and_fact):
    """Marks exactly 45.0 satisfy min_marks_percent_default for General student."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=45.0,
        category="General",
        is_pwd=False,
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.ELIGIBLE
    # Overall status capped at POTENTIALLY_ELIGIBLE due to unmodeled conditions
    assert result.status is EligibilityStatus.POTENTIALLY_ELIGIBLE
    assert len(result.unmodeled_conditions) > 0


def test_boundary_marks_exactly_40_reserved_qualifies(db_session, fake_pathway_and_fact):
    """Marks exactly 40.0 qualify for reserved category threshold (40.0%)."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=40.0,
        category="SEBC",
        is_pwd=False,
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.POTENTIALLY_ELIGIBLE
    assert "40.0%" in marks_crit.reason
    assert "Confirm both the marks relaxation and your reservation eligibility with ACPC" in marks_crit.reason
    assert result.status is EligibilityStatus.POTENTIALLY_ELIGIBLE


def test_boundary_marks_just_below_40_fails(db_session, fake_pathway_and_fact):
    """Marks just below 40.0 (39.9%) fail unconditionally even for reserved category."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=39.9,
        category="SC",
        is_pwd=True,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.NOT_ELIGIBLE
    assert "below every official threshold" in marks_crit.reason
    assert result.status is EligibilityStatus.NOT_ELIGIBLE


def test_boundary_marks_none_gives_insufficient_data(db_session, fake_pathway_and_fact):
    """Marks None yields INSUFFICIENT_VERIFIED_DATA with missing_inputs=['marks_percent']."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=None,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "marks_percent" in marks_crit.missing_inputs
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_marks_in_between_general_non_pwd_not_eligible(db_session, fake_pathway_and_fact):
    """General student with marks in-between (42.0%) and is_pwd=False is NOT_ELIGIBLE."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=42.0,
        category="General",
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.NOT_ELIGIBLE
    assert "below required 45.0% for General/Open category" in marks_crit.reason
    assert result.status is EligibilityStatus.NOT_ELIGIBLE


def test_marks_in_between_obc_student_gives_insufficient_data_with_sebc_explanation(
    db_session, fake_pathway_and_fact
):
    """OBC student in-between gives missing_inputs=['pathway.reserved_categories.obc'] with SEBC explanation."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=42.0,
        category="OBC",
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert marks_crit.missing_inputs == ["pathway.reserved_categories.obc"]
    assert "SEBC" in marks_crit.reason
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_marks_in_between_reserved_category_qualifies(db_session, fake_pathway_and_fact):
    """Reserved category (e.g. ST) student in-between (42.0%) is POTENTIALLY_ELIGIBLE."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=42.0,
        category="ST",
        is_pwd=False,
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.POTENTIALLY_ELIGIBLE
    assert "Confirm both the marks relaxation and your reservation eligibility with ACPC" in marks_crit.reason
    assert result.status is EligibilityStatus.POTENTIALLY_ELIGIBLE


def test_marks_in_between_absent_pwd_threshold_missing_pathway_input(
    db_session, fake_pathway_and_fact
):
    """When fact has no PWD concession, General student with marks in-between has missing_inputs=['pathway.min_marks_percent_pwd']."""
    pathway, _ = fake_pathway_and_fact
    # Student has is_pwd=True, marks 42.0
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=42.0,
        category="General",
        is_pwd=True,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "pathway.min_marks_percent_pwd" in marks_crit.missing_inputs
    assert "is_pwd" not in marks_crit.missing_inputs


def test_missing_marks_fact_gives_insufficient_verified_data(db_session):
    """When admission.rules is loaded but admission.marks is absent, marks criterion is INSUFFICIENT_VERIFIED_DATA."""
    rules_payload = {
        "branch_mapping": "any",
        "entry_semester": 3,
    }
    pathway, _ = create_pathway_with_verified_fact(
        db_session,
        from_level="Diploma",
        to_level="Undergraduate",
        branch_mapping="any",
        authority="ACPC",
        state="Gujarat",
        requirements=rules_payload,
        effective_academic_year="2026-2027",
        url=FAKE_OFFICIAL_URL,
        content=FAKE_NOTICE_CONTENT,
        fact_key="admission.rules",
        authority_scope=["pathway.admission.rules"],
        publisher="ACPC",
        override_unconfirmed=True,
    )
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=70.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "pathway.admission.marks" in marks_crit.missing_inputs
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_never_eligible_while_unmodeled_conditions_non_empty(db_session, fake_pathway_and_fact):
    """Overall status is capped at POTENTIALLY_ELIGIBLE and never ELIGIBLE when unmodeled_conditions exist."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=85.0,
        category="General",
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    # All criteria pass
    assert all(c.status is EligibilityStatus.ELIGIBLE for c in result.criteria)
    # But overall status must be POTENTIALLY_ELIGIBLE
    assert result.status is EligibilityStatus.POTENTIALLY_ELIGIBLE
    assert len(result.unmodeled_conditions) > 0


def test_unmodeled_conditions_ddcet_and_category_variations(db_session, fake_pathway_and_fact):
    """Check DDCET appearance condition and Gujarat-origin reserved seats condition."""
    pathway, _ = fake_pathway_and_fact

    # 1. Without DDCET entrance exam status
    prof_no_ddcet = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=85.0,
        category="General",
        domicile_state="Gujarat",
        entrance_exam_status=None,
    )
    res_1 = evaluate_pathway(prof_no_ddcet, pathway, db=db_session)
    assert any("DDCET" in cond for cond in res_1.unmodeled_conditions)
    assert not any("Gujarat-origin" in cond for cond in res_1.unmodeled_conditions)

    # 2. With reserved category (SC) -> adds Gujarat-origin condition
    prof_sc = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=85.0,
        category="SC",
        domicile_state="Gujarat",
        entrance_exam_status={"exam": "DDCET", "status": "appeared"},
    )
    res_2 = evaluate_pathway(prof_sc, pathway, db=db_session)
    assert not any("DDCET" in cond for cond in res_2.unmodeled_conditions)
    assert any("Gujarat-origin" in cond for cond in res_2.unmodeled_conditions)


def test_assessment_carries_effective_academic_year_and_evidence(
    db_session, fake_pathway_and_fact
):
    """Assessment populates effective_academic_year and source evidence list."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=60.0,
        category="General",
        domicile_state="Gujarat",
        entrance_exam_status=["ddcet"],
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.effective_academic_year == FAKE_YEAR
    assert len(result.evidence) >= 2
    for ev in result.evidence:
        assert "url" in ev
        assert "publisher" in ev
        assert "verified_at" in ev
        assert "fingerprint_prefix" in ev
        assert "academic_year" in ev


def test_counsellor_ignores_pathway_side_gaps():
    """Counsellor _scholarship_actions ignores missing_inputs starting with 'pathway.'."""
    from app.services.eligibility import EligibilityAssessment
    from app.services.student_context import StudentContext

    scholarship = models.Scholarship(
        title="Test Scheme",
        state="Gujarat",
    )
    assessment = EligibilityAssessment(
        status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
        score=50.0,
        title="Test Scheme",
        criteria=[],
        missing_inputs=["pathway.reserved_categories.obc", "pathway.admission.marks", "marks_percent"],
    )
    from app.services.student_context import Preferences
    context = StudentContext(profile=StudentProfile(), preferences=Preferences(), missing_fields=[])
    actions = counsellor._scholarship_actions(scholarship, assessment, context)
    assert not any("pathway" in act.lower() for act in actions)
    assert any("marks percent" in act for act in actions)


# --- 5. Loader Tests: Create, Add-Fact, Supersede, Modes -------------------

def test_loader_requires_one_mode_flag(tmp_path):
    """Loader requires exactly one of --create, --add-fact, --supersede."""
    notice_file = tmp_path / "fake_notice.bin"
    notice_file.write_bytes(b"FAKE NOTICE BINARY CONTENT")

    with pytest.raises(SystemExit) as exc:
        loader_main([
            "--notice-file", str(notice_file),
            "--url", FAKE_OFFICIAL_URL,
        ])
    assert exc.value.code == 2


def test_loader_refuses_unconfirmed_allowlist_domain_without_override(tmp_path):
    """Loader refuses allowlisted domain marked unconfirmed unless override is passed."""
    notice_file = tmp_path / "fake_notice.bin"
    notice_file.write_bytes(b"FAKE NOTICE BINARY CONTENT")

    exit_code = loader_main([
        "--create",
        "--notice-file", str(notice_file),
        "--url", FAKE_UNCONFIRMED_URL,
    ])
    assert exit_code == 3


def test_loader_accepts_confirmed_allowlist_domains_without_override(tmp_path, capsys):
    """Loader accepts confirmed=True domain without --override-unconfirmed."""
    notice_file = tmp_path / "fake_notice.bin"
    notice_file.write_bytes(b"FAKE NOTICE BINARY CONTENT")

    exit_code = loader_main([
        "--create",
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["mode"] == "dry-run"
    assert summary["status"] == "validated_not_persisted"


def test_loader_computes_fingerprint_from_raw_bytes(tmp_path, capsys):
    """Loader computes SHA-256 fingerprint from raw bytes of input file (PDF/binary allowed)."""
    raw_binary_content = b"%PDF-1.4 \x00\xff\xfe FAKE_BINARY_PDF_STREAM"
    notice_file = tmp_path / "fake_notice.pdf"
    notice_file.write_bytes(raw_binary_content)

    expected_fp = fingerprint_content(raw_binary_content)

    exit_code = loader_main([
        "--create",
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["fingerprint_prefix"] == expected_fp[:12]


def test_loader_existing_row_without_supersede_is_error(tmp_path, monkeypatch):
    """Running loader with --create against existing pathway row fails with exit code 6."""
    db_file = tmp_path / "test_supersede.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    engine = create_engine(db_url)
    models.Base.metadata.create_all(engine)
    engine.dispose()

    notice_file = tmp_path / "fake_notice.pdf"
    notice_file.write_bytes(b"FAKE NOTICE INITIAL")

    # Initial write
    exit_code = loader_main([
        "--create",
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code == 0

    # Second run with --create must error
    exit_code_dup = loader_main([
        "--create",
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code_dup == 6


def test_loader_add_fact_mode(tmp_path, capsys, monkeypatch):
    """--add-fact attaches an additional verified fact (e.g. admission.marks) to existing pathway."""
    db_file = tmp_path / "test_add_fact.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    engine = create_engine(db_url)
    models.Base.metadata.create_all(engine)
    engine.dispose()

    notice_rules = tmp_path / "rules.pdf"
    notice_rules.write_bytes(b"RULES NOTICE")
    notice_marks = tmp_path / "marks.pdf"
    notice_marks.write_bytes(b"MARKS NOTICE")

    # 1. Create with admission.rules
    exit_create = loader_main([
        "--create",
        "--notice-file", str(notice_rules),
        "--url", FAKE_OFFICIAL_URL,
        "--fact-key", "admission.rules",
        "--academic-year", "cycle_independent",
        "--pathway-cycle", "2026-2027",
        "--write",
    ])
    assert exit_create == 0
    capsys.readouterr()

    # 2. Add-fact dry-run
    exit_add_dry = loader_main([
        "--add-fact",
        "--notice-file", str(notice_marks),
        "--url", FAKE_OFFICIAL_URL,
        "--fact-key", "admission.marks",
        "--academic-year", "2026-2027",
    ])
    assert exit_add_dry == 0
    cap_dry = capsys.readouterr()
    dry_sum = json.loads(cap_dry.out)
    assert dry_sum["mode"] == "dry-run"
    assert dry_sum["action"] == "add_fact"
    assert dry_sum["fact_key"] == "admission.marks"

    # 3. Add-fact write
    exit_add_write = loader_main([
        "--add-fact",
        "--notice-file", str(notice_marks),
        "--url", FAKE_OFFICIAL_URL,
        "--fact-key", "admission.marks",
        "--academic-year", "2026-2027",
        "--write",
    ])
    assert exit_add_write == 0
    cap_write = capsys.readouterr()
    write_sum = json.loads(cap_write.out)
    assert write_sum["mode"] == "write"
    assert write_sum["action"] == "add_fact"
    assert write_sum["status"] == "fact_added_persisted"
    assert write_sum["fact_id"] is not None


def test_loader_dry_run_with_supersede_prints_ids_and_prefixes_only(tmp_path, capsys, monkeypatch):
    """Dry run with --supersede prints what would be superseded (IDs and fingerprint prefixes only)."""
    db_file = tmp_path / "test_supersede_dry.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    engine = create_engine(db_url)
    models.Base.metadata.create_all(engine)
    engine.dispose()

    notice_file_v1 = tmp_path / "fake_notice_v1.pdf"
    notice_file_v1.write_bytes(b"FAKE NOTICE V1 RAW BYTES")

    exit_code_1 = loader_main([
        "--create",
        "--notice-file", str(notice_file_v1),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code_1 == 0
    capsys.readouterr()

    notice_file_v2 = tmp_path / "fake_notice_v2.pdf"
    notice_file_v2.write_bytes(b"FAKE NOTICE V2 REVISED BYTES")

    exit_code_dry = loader_main([
        "--supersede",
        "--notice-file", str(notice_file_v2),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code_dry == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["mode"] == "dry-run"
    assert summary["status"] == "supersede_validated_not_persisted"
    assert summary["pathway_id"] is not None
    assert summary["supersedes_fact_id"] is not None
    assert summary["supersedes_fingerprint_prefix"] is not None
    assert len(summary["supersedes_fingerprint_prefix"]) == 12


def test_loader_write_with_supersede_persists(tmp_path, capsys, monkeypatch):
    """Write with --supersede persists new fact and updates pathway atomically."""
    db_file = tmp_path / "test_supersede_write.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    engine = create_engine(db_url)
    models.Base.metadata.create_all(engine)
    engine.dispose()

    notice_file_v1 = tmp_path / "fake_notice_v1.pdf"
    notice_file_v1.write_bytes(b"FAKE NOTICE V1")

    exit_code_1 = loader_main([
        "--create",
        "--notice-file", str(notice_file_v1),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code_1 == 0
    capsys.readouterr()

    notice_file_v2 = tmp_path / "fake_notice_v2.pdf"
    notice_file_v2.write_bytes(b"FAKE NOTICE V2")

    exit_code_write = loader_main([
        "--supersede",
        "--notice-file", str(notice_file_v2),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code_write == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["mode"] == "write"
    assert summary["status"] == "superseded_persisted"
    assert summary["pathway_id"] is not None
    assert summary["fact_id"] is not None
    assert summary["superseded_fact_id"] is not None


# --- 6. Engine Verification, Status and Invariant Tests ---------------------

def test_engine_missing_all_facts_gives_insufficient_verified_data(db_session):
    """If pathway has no current facts, engine returns insufficient_verified_data."""
    pathway = models.EducationPathway(
        from_level="Diploma",
        to_level="Undergraduate",
        branch_mapping="any",
        authority="ACPC",
        state="Gujarat",
        requirements_json={},
        effective_academic_year="2026-2027",
        current_fact_id=None,
    )
    db_session.add(pathway)
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=50.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any(c.name == "Verified Evidence" for c in result.criteria)


def test_engine_superseded_fact_gives_insufficient_verified_data(db_session, fake_pathway_and_fact):
    """If all facts for pathway are superseded, engine returns insufficient_verified_data."""
    pathway, rules_fact = fake_pathway_and_fact
    # Mark all facts superseded
    facts = db_session.query(models.VerifiedFact).filter(models.VerifiedFact.subject_id == pathway.id).all()
    for f in facts:
        f.verification_status = "superseded"
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=50.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any("not current" in c.reason for c in result.criteria)


def test_engine_expired_fact_gives_insufficient_verified_data(db_session, fake_pathway_and_fact):
    """If a fact linked to pathway has expired, engine returns insufficient_verified_data."""
    pathway, rules_fact = fake_pathway_and_fact
    rules_fact.effective_to = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=50.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any("expired" in c.reason for c in result.criteria)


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

    mod.op = MockOp()

    with pytest.raises(RuntimeError, match="Cannot downgrade"):
        mod.downgrade()
