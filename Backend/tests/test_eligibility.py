"""Deterministic eligibility: per-criterion outcomes and overall status.

Pure unit tests — no DB, no HTTP, no network. The opportunity is a plain
dataclass, which proves `evaluate()` reads nothing but its two arguments and
therefore cannot consult semantic similarity, an LLM, or a stored embedding.
"""

from dataclasses import dataclass, replace

from app.services.eligibility import (
    EligibilityStatus,
    StudentProfile,
    evaluate,
)


@dataclass
class FakeScholarship:
    """Duck-typed stand-in for models.Scholarship (no session, no DB)."""

    id: int = 1
    title: str = "Test Scheme"
    provider: str = "Gov"
    state: str | None = "All India"
    education_level: str | None = "Diploma"
    category: str | None = "All"
    min_marks_percent: float | None = 50.0
    max_family_income: int | None = 600000
    pwd_only: bool = False
    gender_eligibility: str | None = None
    amount: str | None = "₹50,000 per annum"
    deadline: str | None = "2026-12-31"
    apply_link: str | None = "https://scholarships.gov.in"
    is_active: bool = True


FULL_PROFILE = StudentProfile(
    state="Gujarat",
    category="General",
    education_level="Diploma",
    marks_percent=70.0,
    family_income=400000,
    is_pwd=False,
    gender="female",
)


def _criterion(assessment, name):
    return next(c for c in assessment.criteria if c.name == name)


# --- fully decided outcomes -------------------------------------------------

def test_full_profile_matching_open_scheme_is_eligible():
    assessment = evaluate(FULL_PROFILE, FakeScholarship())

    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert all(c.status is EligibilityStatus.ELIGIBLE for c in assessment.criteria)
    assert assessment.missing_inputs == []
    assert assessment.score == 100.0


def test_category_restricted_scheme_is_not_eligible_for_general_student():
    """Acceptance scenario: a General student is never told an SC-only scheme applies."""
    assessment = evaluate(FULL_PROFILE, FakeScholarship(category="SC"))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert _criterion(assessment, "Category").status is EligibilityStatus.NOT_ELIGIBLE
    assert assessment.score < 100.0


def test_pwd_only_scheme_is_not_eligible_for_non_pwd_student():
    assessment = evaluate(FULL_PROFILE, FakeScholarship(pwd_only=True))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert _criterion(assessment, "PWD Status").status is EligibilityStatus.NOT_ELIGIBLE


def test_state_restricted_scheme_is_not_eligible_for_another_domicile():
    assessment = evaluate(FULL_PROFILE, FakeScholarship(state="Maharashtra"))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert _criterion(assessment, "State").status is EligibilityStatus.NOT_ELIGIBLE


def test_marks_below_cutoff_is_not_eligible():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=40.0,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(min_marks_percent=60.0))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert _criterion(assessment, "Marks").status is EligibilityStatus.NOT_ELIGIBLE


def test_income_above_ceiling_is_not_eligible():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=900000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(max_family_income=600000))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert _criterion(assessment, "Family Income").status is EligibilityStatus.NOT_ELIGIBLE


# --- missing student input --------------------------------------------------

def test_missing_income_with_income_ceiling_is_potentially_eligible():
    """Regression: an unstated income must never be scored as a pass."""
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=None,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(max_family_income=600000))

    assert assessment.status is EligibilityStatus.POTENTIALLY_ELIGIBLE
    assert _criterion(assessment, "Family Income").status is (
        EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    )
    assert assessment.missing_inputs == ["family_income"]
    assert assessment.score == 92.5


def test_missing_marks_with_cutoff_is_potentially_eligible():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=None,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(min_marks_percent=60.0))

    assert assessment.status is EligibilityStatus.POTENTIALLY_ELIGIBLE
    assert _criterion(assessment, "Marks").status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_missing_category_on_reserved_scheme_is_insufficient_verified_data():
    profile = StudentProfile(
        state="Gujarat",
        category=None,
        education_level="Diploma",
        marks_percent=70.0,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(category="SC"))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert assessment.missing_inputs == ["category"]


def test_missing_education_level_is_insufficient_verified_data():
    profile = StudentProfile(state="Gujarat", category="General")

    assessment = evaluate(profile, FakeScholarship())

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "education_level" in assessment.missing_inputs


def test_missing_pwd_status_on_pwd_only_scheme_is_insufficient_verified_data():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=400000,
        is_pwd=None,
    )

    assessment = evaluate(profile, FakeScholarship(pwd_only=True))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert assessment.missing_inputs == ["is_pwd"]


# --- gender -----------------------------------------------------------------

def test_gender_restricted_scheme_matching_gender_is_eligible():
    profile = replace(FULL_PROFILE, gender="female")

    assessment = evaluate(profile, FakeScholarship(gender_eligibility="female"))

    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert _criterion(assessment, "Gender").status is EligibilityStatus.ELIGIBLE
    assert assessment.score == 100.0


def test_gender_restricted_scheme_non_matching_gender_is_not_eligible():
    profile = replace(FULL_PROFILE, gender="male")

    assessment = evaluate(profile, FakeScholarship(gender_eligibility="female"))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert _criterion(assessment, "Gender").status is EligibilityStatus.NOT_ELIGIBLE


def test_missing_gender_on_gender_restricted_scheme_is_insufficient_verified_data():
    profile = replace(FULL_PROFILE, gender=None)

    assessment = evaluate(profile, FakeScholarship(gender_eligibility="female"))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert assessment.eligible is False
    assert assessment.missing_inputs == ["gender"]
    gender = _criterion(assessment, "Gender")
    assert gender.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert gender.missing_inputs == ["gender"]


def test_open_scheme_needs_no_gender_input():
    profile = replace(FULL_PROFILE, gender=None)

    assessment = evaluate(profile, FakeScholarship(gender_eligibility=None))

    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert _criterion(assessment, "Gender").status is EligibilityStatus.ELIGIBLE
    assert "gender" not in assessment.missing_inputs


def test_unrecognised_scheme_gender_is_insufficient_verified_data():
    assessment = evaluate(FULL_PROFILE, FakeScholarship(gender_eligibility="unknown-value"))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "scheme.gender_eligibility" in assessment.missing_inputs
    assert _criterion(assessment, "Gender").status is (
        EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    )


def test_unrecognised_student_gender_is_insufficient_verified_data():
    profile = replace(FULL_PROFILE, gender="genderfluid")

    assessment = evaluate(profile, FakeScholarship(gender_eligibility="female"))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "gender" in assessment.missing_inputs
    assert _criterion(assessment, "Gender").status is (
        EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    )


def test_empty_profile_on_open_scheme_is_insufficient_verified_data():
    assessment = evaluate(StudentProfile(), FakeScholarship())

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert assessment.score < 100.0


def test_decided_failure_outranks_missing_inputs():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=None,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(category="SC"))

    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE


# --- criteria that do not need the student's input --------------------------

def test_open_scheme_needs_no_domicile_state():
    profile = StudentProfile(
        state=None,
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(state="All India"))

    assert assessment.status is EligibilityStatus.ELIGIBLE


def test_zero_marks_cutoff_needs_no_marks_input():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=None,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(min_marks_percent=0.0))

    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert _criterion(assessment, "Marks").status is EligibilityStatus.ELIGIBLE


def test_no_income_ceiling_needs_no_income_input():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=None,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(max_family_income=None))

    assert assessment.status is EligibilityStatus.ELIGIBLE


def test_education_level_comparison_is_case_insensitive():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="diploma",
        marks_percent=70.0,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(education_level="Diploma"))

    assert _criterion(assessment, "Education Level").status is EligibilityStatus.ELIGIBLE


# --- unrecorded opportunity fields are not assumptions ---------------------

def test_scheme_without_recorded_marks_requirement_is_not_assumed_open():
    assessment = evaluate(FULL_PROFILE, FakeScholarship(min_marks_percent=None))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert _criterion(assessment, "Marks").status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_scheme_without_recorded_state_is_insufficient_verified_data():
    assessment = evaluate(FULL_PROFILE, FakeScholarship(state=None))

    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert _criterion(assessment, "State").status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


# --- stable shape ----------------------------------------------------------

def test_criterion_names_weights_and_order_are_stable():
    assessment = evaluate(FULL_PROFILE, FakeScholarship())

    assert [c.name for c in assessment.criteria] == [
        "State",
        "Category",
        "Education Level",
        "Family Income",
        "Marks",
        "PWD Status",
        "Gender",
    ]
    assert [c.weight for c in assessment.criteria] == [
        20.0,
        20.0,
        20.0,
        15.0,
        15.0,
        10.0,
        0.0,
    ]


# --- vocabulary: a mismatch is not automatically a decided failure ----------

def test_class_12_alias_matches_a_class_11_12_scheme():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="12th",
        marks_percent=80.0,
        family_income=200000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(education_level="Class 11-12"))

    assert _criterion(assessment, "Education Level").status is EligibilityStatus.ELIGIBLE
    assert assessment.status is EligibilityStatus.ELIGIBLE


def test_in_vocabulary_level_mismatch_is_still_a_decided_failure():
    """Aliasing must not soften a real mismatch between two known levels."""
    assessment = evaluate(FULL_PROFILE, FakeScholarship(education_level="PG"))

    assert _criterion(assessment, "Education Level").status is EligibilityStatus.NOT_ELIGIBLE
    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE


def test_unrecognised_student_level_is_not_a_decided_failure():
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="B.Tech 2nd year",
        marks_percent=80.0,
        family_income=200000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(education_level="UG"))

    assert _criterion(assessment, "Education Level").status is (
        EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    )
    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "education_level" in assessment.missing_inputs


def test_slash_category_covers_each_of_its_parts():
    for category in ("SC", "ST", "sc"):
        profile = StudentProfile(
            state="Gujarat",
            category=category,
            education_level="Diploma",
            marks_percent=70.0,
            family_income=400000,
            is_pwd=False,
        )

        assessment = evaluate(profile, FakeScholarship(category="SC/ST"))

        assert _criterion(assessment, "Category").status is EligibilityStatus.ELIGIBLE, category


def test_unrecognised_scheme_category_is_not_a_decided_failure():
    assessment = evaluate(FULL_PROFILE, FakeScholarship(category="DNT"))

    assert _criterion(assessment, "Category").status is (
        EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    )
    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA


def test_unrecognised_student_category_is_not_a_decided_failure():
    profile = StudentProfile(
        state="Gujarat",
        category="VJNT",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=400000,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(category="SC"))

    assert _criterion(assessment, "Category").status is (
        EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    )


# --- unrecorded scheme fields are reported as the row's gap -----------------

def test_unrecorded_income_ceiling_is_reported_as_a_record_gap():
    """`max_family_income IS NULL` is this dataset's "no ceiling" convention
    (seed.py), so it stays a pass — but the reason must not promise that no
    ceiling exists."""
    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=None,
        is_pwd=False,
    )

    assessment = evaluate(profile, FakeScholarship(max_family_income=None))

    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert "confirm" in _criterion(assessment, "Family Income").reason.lower()


# --- the criterion registry is a safe extension seam ------------------------

def test_adding_a_criterion_keeps_the_score_inside_zero_to_one_hundred(monkeypatch):
    """Regression: with a hard-coded weight maximum, appending the future
    pathway criteria pushed the score above its documented 0–100 range."""
    import app.services.eligibility as eligibility
    from app.services.eligibility import CriterionAssessment

    def extra_check(profile, scheme):
        return CriterionAssessment(
            name="Branch",
            status=EligibilityStatus.INSUFFICIENT_VERIFIED_DATA,
            weight=20.0,
            reason="Your branch is not stated",
            missing_inputs=["current_branch"],
        )

    monkeypatch.setattr(
        eligibility, "_CRITERION_CHECKS", [*eligibility._CRITERION_CHECKS, extra_check]
    )

    assessment = eligibility.evaluate(FULL_PROFILE, FakeScholarship())

    assert 0.0 <= assessment.score <= 100.0
    assert assessment.status is EligibilityStatus.POTENTIALLY_ELIGIBLE


# --- Karnataka SC/ST scheme category eligibility (id 13 regression) ---------

def test_karnataka_sc_st_scheme_sc_student_is_eligible():
    karnataka_scheme = FakeScholarship(
        id=13,
        title="Karnataka Post-Matric Scholarship for SC/ST Students",
        state="Karnataka",
        education_level="UG",
        min_marks_percent=45.0,
        max_family_income=250000,
        category="SC/ST",
        pwd_only=False,
    )
    profile = StudentProfile(
        state="Karnataka",
        category="SC",
        education_level="UG",
        marks_percent=60.0,
        family_income=200000,
        is_pwd=False,
    )
    assessment = evaluate(profile, karnataka_scheme)
    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert assessment.eligible is True
    assert _criterion(assessment, "Category").status is EligibilityStatus.ELIGIBLE


def test_karnataka_sc_st_scheme_st_student_is_eligible():
    karnataka_scheme = FakeScholarship(
        id=13,
        title="Karnataka Post-Matric Scholarship for SC/ST Students",
        state="Karnataka",
        education_level="UG",
        min_marks_percent=45.0,
        max_family_income=250000,
        category="SC/ST",
        pwd_only=False,
    )
    profile = StudentProfile(
        state="Karnataka",
        category="ST",
        education_level="UG",
        marks_percent=60.0,
        family_income=200000,
        is_pwd=False,
    )
    assessment = evaluate(profile, karnataka_scheme)
    assert assessment.status is EligibilityStatus.ELIGIBLE
    assert assessment.eligible is True
    assert _criterion(assessment, "Category").status is EligibilityStatus.ELIGIBLE


def test_karnataka_sc_st_scheme_general_student_is_not_eligible():
    karnataka_scheme = FakeScholarship(
        id=13,
        title="Karnataka Post-Matric Scholarship for SC/ST Students",
        state="Karnataka",
        education_level="UG",
        min_marks_percent=45.0,
        max_family_income=250000,
        category="SC/ST",
        pwd_only=False,
    )
    profile = StudentProfile(
        state="Karnataka",
        category="General",
        education_level="UG",
        marks_percent=60.0,
        family_income=200000,
        is_pwd=False,
    )
    assessment = evaluate(profile, karnataka_scheme)
    assert assessment.status is EligibilityStatus.NOT_ELIGIBLE
    assert assessment.eligible is False
    assert _criterion(assessment, "Category").status is EligibilityStatus.NOT_ELIGIBLE


def test_karnataka_sc_st_scheme_missing_category_is_insufficient_verified_data():
    karnataka_scheme = FakeScholarship(
        id=13,
        title="Karnataka Post-Matric Scholarship for SC/ST Students",
        state="Karnataka",
        education_level="UG",
        min_marks_percent=45.0,
        max_family_income=250000,
        category="SC/ST",
        pwd_only=False,
    )
    profile = StudentProfile(
        state="Karnataka",
        category=None,
        education_level="UG",
        marks_percent=60.0,
        family_income=200000,
        is_pwd=False,
    )
    assessment = evaluate(profile, karnataka_scheme)
    assert assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert assessment.eligible is False
    category_criterion = _criterion(assessment, "Category")
    assert category_criterion.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA
    assert "category" in category_criterion.missing_inputs
    assert "category" in assessment.missing_inputs
