"""Hermetic tests for education pathways, verified facts linking, and deterministic evaluation.

All fixtures strictly use obviously fake values (marks like 11.1, synthetic authority)
so nobody mistakes them for real rules, while adhering to controlled vocabularies.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import models
from app.services.eligibility import CONTROLLED_CATEGORY_VOCABULARY, EligibilityStatus
from app.services.evidence import (
    ACPC_S3WAAS_TENANT_PREFIX,
    OFFICIAL_SOURCE_ALLOWLIST,
    S3WAAS_CDN_HOST,
    create_pathway_with_verified_fact,
    fingerprint_content,
    is_official_domain_confirmed,
    record_verified_fact,
    validate_official_url,
    _is_valid_branch_mapping,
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
FAKE_UNCONFIRMED_URL = "https://scholarships.gov.in/fake-notice"
FAKE_ACPC_URL = "https://acpc.gujarat.gov.in/fake-notice"
FAKE_GTU_URL = "https://gtu.ac.in/fake-notice"
FAKE_NOTICE_CONTENT = b"FAKE_NOTICE_CONTENT_D2D_CYCLE_2026_ADMISSIONS_V1"
FAKE_AUTHORITY = "FAKE_AUTHORITY_ACPC"
FAKE_STATE = "Gujarat"
FAKE_YEAR = "2024-2025"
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
        },
        "min_marks_percent_pwd": 8.0,
        "branch_mapping": {
            "mechanical_engineering": ["mechanical_engineering"],
            "computer_engineering": ["computer_engineering", "information_technology"],
        },
        "domicile_required": True,
    }
    branch_mapping = requirements["branch_mapping"]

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
        authority_scope=["pathway.admission.requirements"],
        publisher="Admission Committee for Professional Courses, Gujarat",
        override_unconfirmed=True,
    )
    return pathway, fact


# --- 1. Allowlist Confirmation Status & Security Tests (A4) -----------------

def test_allowlist_domain_confirmed_statuses():
    """Verify official allowlist confirmation flags per specification (A4)."""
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


# --- 2. Atomic Link, Projection, and Read-from-Fact Tests (A1) --------------

def test_pathway_row_atomic_link_and_requirements_parity(db_session, fake_pathway_and_fact):
    """Test that pathway cannot exist without verified fact and requirements match."""
    pathway, fact = fake_pathway_and_fact
    assert pathway.id is not None
    assert fact.id is not None
    assert pathway.current_fact_id == fact.id
    assert pathway.requirements_json == fact.value_json["value"]
    assert pathway.branch_mapping == fact.value_json["value"]["branch_mapping"]


def test_supersede_updates_current_fact_id_in_same_transaction(db_session, fake_pathway_and_fact):
    """Superseding a fact updates current_fact_id, requirements_json, and branch_mapping projection."""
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
        "min_marks_percent_pwd": 10.5,
        "branch_mapping": "any",
        "domicile_required": True,
    }

    new_fact = record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.requirements",
        value=new_requirements,
        url=FAKE_OFFICIAL_URL,
        content=b"FAKE_REVISED_NOTICE_2026_RAW_BYTES",
        authority_scope=["pathway.admission.requirements"],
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
    assert pathway.branch_mapping == "any"


def test_evaluate_pathway_reads_branch_eligibility_only_from_fact_never_table_column(
    db_session, fake_pathway_and_fact
):
    """evaluate_pathway reads branch eligibility strictly from fact, ignoring mutated table column."""
    pathway, fact = fake_pathway_and_fact

    # The verified fact has branch_mapping admitting "mechanical_engineering"
    # Mutate the table column to a restrictive unrelated mapping
    pathway.branch_mapping = {"civil_engineering": ["civil_engineering"]}
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=20.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    # Decisions must follow fact (which permits Mechanical Engineering), NOT pathway.branch_mapping
    assert result.status is EligibilityStatus.ELIGIBLE
    branch_crit = next(c for c in result.criteria if c.name == "Branch Eligibility")
    assert branch_crit.status is EligibilityStatus.ELIGIBLE


def test_evaluate_pathway_supports_explicit_any_branch_mapping(db_session, fake_pathway_and_fact):
    """Fact with branch_mapping='any' allows any recognized discipline."""
    pathway, _ = fake_pathway_and_fact

    new_requirements = {
        "min_marks_percent_by_category": {"default": 11.1},
        "branch_mapping": "any",
    }
    record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.requirements",
        value=new_requirements,
        url=FAKE_OFFICIAL_URL,
        content=b"FAKE_NOTICE_ANY_BRANCH",
        authority_scope=["pathway.admission.requirements"],
        academic_year=FAKE_YEAR,
    )
    db_session.refresh(pathway)

    # Mechanical student
    prof_mech = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=15.0,
        category="General",
        domicile_state="Gujarat",
    )
    res_mech = evaluate_pathway(prof_mech, pathway, db=db_session)
    assert res_mech.status is EligibilityStatus.ELIGIBLE
    b_crit = next(c for c in res_mech.criteria if c.name == "Branch Eligibility")
    assert b_crit.status is EligibilityStatus.ELIGIBLE
    assert "any discipline" in b_crit.reason

    # Unrecognized branch still yields INSUFFICIENT_VERIFIED_DATA, never NOT_ELIGIBLE
    prof_unrec = StudentProfile(
        education_level="Diploma",
        current_branch=FAKE_UNRECOGNIZED_BRANCH,
        marks_percent=15.0,
        category="General",
        domicile_state="Gujarat",
    )
    res_unrec = evaluate_pathway(prof_unrec, pathway, db=db_session)
    assert res_unrec.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    b_unrec = next(c for c in res_unrec.criteria if c.name == "Branch Eligibility")
    assert b_unrec.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_branch_mapping_validation(monkeypatch):
    """Branch mapping validates 'any', valid dictionaries, lists, and rejects invalid branches."""
    assert _is_valid_branch_mapping("any") is True
    assert _is_valid_branch_mapping("ANY") is True
    assert _is_valid_branch_mapping({"mechanical_engineering": ["automobile_engineering"]}) is True
    assert _is_valid_branch_mapping(["mechanical_engineering", "civil_engineering"]) is True

    # Unknown / fake branches are rejected unless injected via monkeypatch
    assert _is_valid_branch_mapping({"fake_branch_x": ["mechanical_engineering"]}) is False
    monkeypatch.setitem(BRANCH_VOCABULARY, "fake_branch_x", "fake_branch_x")
    assert _is_valid_branch_mapping({"fake_branch_x": ["mechanical_engineering"]}) is True

    # Invalid mappings
    assert _is_valid_branch_mapping("unknown_branch_mode") is False
    assert _is_valid_branch_mapping({"invalid_cosmic_branch": ["me"]}) is False
    assert _is_valid_branch_mapping([]) is False
    assert _is_valid_branch_mapping({}) is False
    assert _is_valid_branch_mapping(12345) is False


# --- 3. Category and PWD Marks Logic Tests (A2, A3) -------------------------

def test_marks_logic_highest_threshold_passes_unconditionally(db_session, fake_pathway_and_fact):
    """Marks meeting highest threshold (default 11.1%) are eligible regardless of category or PWD."""
    pathway, _ = fake_pathway_and_fact

    # Unknown category, no PWD stated
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=12.0,  # >= 11.1
        category=None,
        is_pwd=None,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.ELIGIBLE
    assert "highest official requirement" in marks_crit.reason


def test_marks_logic_below_lowest_fails_unconditionally(db_session, fake_pathway_and_fact):
    """Marks below every threshold (< 8.0%) are not_eligible unconditionally."""
    pathway, _ = fake_pathway_and_fact

    # Even with reserved category and PWD, marks below lowest threshold fail
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=7.5,  # < 8.0 lowest
        category="SEBC",
        is_pwd=True,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.NOT_ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.NOT_ELIGIBLE
    assert "below every official threshold" in marks_crit.reason


def test_marks_logic_in_between_qualifying_category(db_session, fake_pathway_and_fact):
    """Marks in-between (10.5%) qualify when student category threshold is satisfied (SEBC 10.0%)."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=10.5,
        category="SEBC",
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.ELIGIBLE
    assert "category SEBC" in marks_crit.reason


def test_marks_logic_in_between_qualifying_pwd(db_session, fake_pathway_and_fact):
    """General student with marks in-between (8.5%) qualifies through is_pwd=True (threshold 8.0%)."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=8.5,  # 8.0 <= 8.5 < 11.1
        category="General",
        is_pwd=True,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.ELIGIBLE
    assert "PWD reservation" in marks_crit.reason


def test_marks_logic_in_between_lowest_of_category_and_pwd(db_session, fake_pathway_and_fact):
    """Student threshold is the lowest of category (SEBC 10.0%) and is_pwd (8.0%)."""
    pathway, _ = fake_pathway_and_fact
    # Marks = 8.5 fails SEBC (10.0%) but passes PWD (8.0%)
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=8.5,
        category="SEBC",
        is_pwd=True,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.ELIGIBLE
    assert "8.0%" in marks_crit.reason


def test_marks_logic_in_between_missing_category_gives_insufficient_data(
    db_session, fake_pathway_and_fact
):
    """Marks in-between with missing category gives insufficient_verified_data with missing_inputs."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=10.5,  # In-between 8.0 and 11.1
        category=None,
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "category" in marks_crit.missing_inputs


def test_marks_logic_in_between_unrecognised_category_gives_insufficient_data(
    db_session, fake_pathway_and_fact
):
    """Marks in-between with unrecognised category gives insufficient_verified_data with missing_inputs."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=10.5,
        category="UnrecognisedCosmicCategory",
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "category" in marks_crit.missing_inputs


def test_marks_logic_in_between_unlisted_recognised_category_gives_insufficient_data(
    db_session, fake_pathway_and_fact
):
    """Recognised category not in mapping with in-between marks gives insufficient_verified_data with missing_inputs."""
    pathway, _ = fake_pathway_and_fact
    # Fact mapping has SEBC (10.0), SC (9.5), ST (9.0), EWS (10.0), default (11.1).
    # "OBC" is a recognised category in vocabulary, but not mapped to SEBC (no silent alias) and not in mapping.
    # Marks 10.5 are in-between lowest (8.0) and highest (11.1).
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=10.5,
        category="OBC",
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "category" in marks_crit.missing_inputs


def test_marks_logic_in_between_absent_pwd_threshold_undecided(
    db_session, fake_pathway_and_fact
):
    """Fact without min_marks_percent_pwd means undecided, not 'no relaxation'."""
    pathway, _ = fake_pathway_and_fact
    # Update fact to have NO min_marks_percent_pwd
    requirements = {
        "min_marks_percent_by_category": {
            "default": 11.1,
            "SEBC": 10.0,
        },
        "branch_mapping": "any",
    }
    record_verified_fact(
        db_session,
        subject_type="pathway",
        subject_id=pathway.id,
        fact_key="admission.requirements",
        value=requirements,
        url=FAKE_OFFICIAL_URL,
        content=b"NOTICE_NO_PWD_KEY",
        authority_scope=["pathway.admission.requirements"],
        academic_year=FAKE_YEAR,
    )
    db_session.refresh(pathway)

    # Student is General, is_pwd=True, marks 10.5 (below 11.1 default, but >= lowest 10.0)
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=10.5,
        category="General",
        is_pwd=True,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "min_marks_percent_pwd" in marks_crit.missing_inputs


def test_marks_logic_in_between_missing_pwd_gives_insufficient_data(
    db_session, fake_pathway_and_fact
):
    """Marks in-between where PWD could qualify student but is_pwd is None yields insufficient_verified_data."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=9.0,  # 8.0 <= 9.0 < 11.1
        category="General",  # General threshold is 11.1
        is_pwd=None,         # If True, student would qualify under 8.0% PWD!
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "is_pwd" in marks_crit.missing_inputs


def test_marks_logic_in_between_known_non_qualifying_fails(
    db_session, fake_pathway_and_fact
):
    """General student with is_pwd=False and marks in-between fails (never silently falls back to default)."""
    pathway, _ = fake_pathway_and_fact
    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
        marks_percent=10.5,  # < 11.1
        category="General",
        is_pwd=False,
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.NOT_ELIGIBLE
    marks_crit = next(c for c in result.criteria if c.name == "Academic Marks")
    assert marks_crit.status is EligibilityStatus.NOT_ELIGIBLE
    assert "below required 11.1%" in marks_crit.reason


def test_category_marks_mapping_rejects_pwd_keys():
    """PWD must not be keyed through category mapping (A2 requirement)."""
    map_with_pwd = {"default": 11.1, "PWD": 8.0}
    assert _is_valid_category_marks_mapping(map_with_pwd) is False

    map_with_is_pwd = {"default": 11.1, "is_pwd": 8.0}
    assert _is_valid_category_marks_mapping(map_with_is_pwd) is False


def test_category_marks_mapping_validation_monkeypatch(monkeypatch):
    """Fake category keys rejected unless injected by monkeypatch."""
    from app.services import evidence
    fake_vocab = frozenset(set(CONTROLLED_CATEGORY_VOCABULARY) | {"fake_reserved"})
    monkeypatch.setattr(evidence, "CONTROLLED_CATEGORY_VOCABULARY", fake_vocab)
    assert _is_valid_category_marks_mapping({"default": 11.1, "fake_reserved": 8.0}) is True
    assert _is_valid_category_marks_mapping({"default": 11.1, "not_in_vocab": 8.0}) is False


def test_pathway_requirements_accepts_dedicated_pwd_threshold():
    """Requirements dictionary accepts dedicated min_marks_percent_pwd (A2 requirement)."""
    valid_req = {
        "min_marks_percent_by_category": {"default": 11.1, "SEBC": 10.0},
        "min_marks_percent_pwd": 8.0,
        "branch_mapping": "any",
    }
    assert _is_valid_pathway_requirements(valid_req) is True

    # Invalid PWD threshold values
    invalid_req_bool = dict(valid_req, min_marks_percent_pwd=True)
    assert _is_valid_pathway_requirements(invalid_req_bool) is False

    invalid_req_neg = dict(valid_req, min_marks_percent_pwd=-5.0)
    assert _is_valid_pathway_requirements(invalid_req_neg) is False


# --- 4. Loader Tests: Supersede, Raw Bytes, and Confirmations (A3) -----------

def test_loader_refuses_unconfirmed_allowlist_domain_without_override(tmp_path):
    """Loader refuses allowlisted domain marked unconfirmed (scholarships.gov.in) unless override is passed."""
    notice_file = tmp_path / "fake_notice.bin"
    notice_file.write_bytes(b"FAKE NOTICE BINARY CONTENT")

    exit_code = loader_main([
        "--notice-file", str(notice_file),
        "--url", FAKE_UNCONFIRMED_URL,
    ])
    assert exit_code == 3


def test_loader_accepts_confirmed_allowlist_domains_without_override(tmp_path, capsys):
    """Loader accepts confirmed=True domain (gujacpc.admissions.nic.in) without --override-unconfirmed."""
    notice_file = tmp_path / "fake_notice.bin"
    notice_file.write_bytes(b"FAKE NOTICE BINARY CONTENT")

    exit_code = loader_main([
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
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code == 0
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert summary["fingerprint_prefix"] == expected_fp[:12]


def test_loader_existing_row_without_supersede_is_error(tmp_path, monkeypatch):
    """Running loader against existing pathway row without --supersede fails with exit code 6."""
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
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code == 0

    # Second run without --supersede must error
    exit_code_dup = loader_main([
        "--notice-file", str(notice_file),
        "--url", FAKE_OFFICIAL_URL,
    ])
    assert exit_code_dup == 6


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
        "--notice-file", str(notice_file_v1),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code_1 == 0
    capsys.readouterr()  # clear buffer

    notice_file_v2 = tmp_path / "fake_notice_v2.pdf"
    notice_file_v2.write_bytes(b"FAKE NOTICE V2 REVISED BYTES")

    exit_code_dry = loader_main([
        "--notice-file", str(notice_file_v2),
        "--url", FAKE_OFFICIAL_URL,
        "--supersede",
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
        "--notice-file", str(notice_file_v1),
        "--url", FAKE_OFFICIAL_URL,
        "--write",
    ])
    assert exit_code_1 == 0
    capsys.readouterr()  # clear buffer from first write

    notice_file_v2 = tmp_path / "fake_notice_v2.pdf"
    notice_file_v2.write_bytes(b"FAKE NOTICE V2")

    exit_code_write = loader_main([
        "--notice-file", str(notice_file_v2),
        "--url", FAKE_OFFICIAL_URL,
        "--supersede",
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


# --- 5. Engine Verification and Invariant Tests -----------------------------

def test_engine_missing_fact_gives_insufficient_verified_data(db_session, fake_pathway_and_fact):
    """If pathway current_fact_id is None, engine returns insufficient_verified_data."""
    pathway, _ = fake_pathway_and_fact
    pathway.current_fact_id = None
    db_session.commit()

    profile = StudentProfile(
        education_level="Diploma",
        current_branch="Mechanical Engineering",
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
        current_branch="Mechanical Engineering",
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
        current_branch="Mechanical Engineering",
        marks_percent=20.0,
        category="General",
        domicile_state="Gujarat",
    )
    result = evaluate_pathway(profile, pathway, db=db_session)
    assert result.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert any("expired" in c.reason for c in result.criteria)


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
