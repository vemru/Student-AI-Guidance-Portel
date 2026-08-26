"""
Rule-based Scholarship Recommendation Engine.

Scores and ranks scholarships against a student's profile so the most
relevant opportunities float to the top.  Every criterion contributes to
a weighted score and produces a human-readable reason, giving the student
clear insight into *why* a scholarship was recommended.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.db.models import Scholarship


# ---------------------------------------------------------------------------
# Student profile value-object
# ---------------------------------------------------------------------------

@dataclass
class StudentProfile:
    state: str                          # e.g. "Gujarat", "Maharashtra"
    category: str                       # SC / ST / OBC / General / EWS / Minority
    education_level: str                # Diploma / UG / PG / Class 11-12
    marks_percent: float = 0.0          # Latest academic percentage
    family_income: Optional[int] = None # Annual family income in INR
    is_pwd: bool = False                # Person with Disability flag


# ---------------------------------------------------------------------------
# Single-scholarship scoring
# ---------------------------------------------------------------------------

@dataclass
class _CriterionResult:
    name: str
    eligible: bool
    weight: float
    reason: str


@dataclass
class ScholarshipMatch:
    scholarship_id: int
    title: str
    provider: Optional[str]
    amount: Optional[str]
    deadline: Optional[str]
    apply_link: Optional[str]
    match_score: float                  # 0 – 100
    eligible: bool                      # hard-fail = False
    criteria: list[dict] = field(default_factory=list)
    tips: list[str] = field(default_factory=list)


def _check_state(profile: StudentProfile, s: Scholarship) -> _CriterionResult:
    if s.state == "All India" or s.state.lower() == profile.state.lower():
        return _CriterionResult(
            "State", True, 20.0,
            f"Open to your state ({profile.state})" if s.state != "All India"
            else "Available across all states (All India)"
        )
    return _CriterionResult(
        "State", False, 0.0,
        f"Restricted to {s.state} — you are from {profile.state}"
    )


def _check_category(profile: StudentProfile, s: Scholarship) -> _CriterionResult:
    if s.category == "All" or s.category.lower() == profile.category.lower():
        return _CriterionResult(
            "Category", True, 20.0,
            f"Your category ({profile.category}) is eligible"
        )
    return _CriterionResult(
        "Category", False, 0.0,
        f"Reserved for {s.category} — you are {profile.category}"
    )


def _check_education(profile: StudentProfile, s: Scholarship) -> _CriterionResult:
    if s.education_level.lower() == profile.education_level.lower():
        return _CriterionResult(
            "Education Level", True, 20.0,
            f"Matches your education level ({profile.education_level})"
        )
    return _CriterionResult(
        "Education Level", False, 0.0,
        f"Requires {s.education_level} — you are in {profile.education_level}"
    )


def _check_income(profile: StudentProfile, s: Scholarship) -> _CriterionResult:
    if s.max_family_income is None:
        return _CriterionResult(
            "Family Income", True, 15.0,
            "No income ceiling — open to all income groups"
        )
    if profile.family_income is None:
        return _CriterionResult(
            "Family Income", True, 10.0,
            f"Income limit is ₹{s.max_family_income:,} — provide your income for a precise match"
        )
    if profile.family_income <= s.max_family_income:
        headroom = s.max_family_income - profile.family_income
        return _CriterionResult(
            "Family Income", True, 15.0,
            f"Your family income (₹{profile.family_income:,}) is within the "
            f"₹{s.max_family_income:,} limit (₹{headroom:,} headroom)"
        )
    return _CriterionResult(
        "Family Income", False, 0.0,
        f"Income limit is ₹{s.max_family_income:,} — yours is ₹{profile.family_income:,}"
    )


def _check_marks(profile: StudentProfile, s: Scholarship) -> _CriterionResult:
    required = s.min_marks_percent or 0.0
    if profile.marks_percent >= required:
        surplus = profile.marks_percent - required
        return _CriterionResult(
            "Marks", True, 15.0,
            f"You have {profile.marks_percent}% — requirement is {required}% "
            f"(+{surplus:.1f}% above cutoff)"
        )
    shortfall = required - profile.marks_percent
    return _CriterionResult(
        "Marks", False, 0.0,
        f"Requires {required}% — you have {profile.marks_percent}% "
        f"({shortfall:.1f}% below cutoff)"
    )


def _check_pwd(profile: StudentProfile, s: Scholarship) -> _CriterionResult:
    if not s.pwd_only:
        return _CriterionResult(
            "PWD Status", True, 10.0,
            "Open to all candidates (PWD not required)"
        )
    if profile.is_pwd:
        return _CriterionResult(
            "PWD Status", True, 10.0,
            "Reserved for PWD candidates — you qualify"
        )
    return _CriterionResult(
        "PWD Status", False, 0.0,
        "Exclusively for PWD candidates"
    )


_ALL_CHECKS = [
    _check_state,
    _check_category,
    _check_education,
    _check_income,
    _check_marks,
    _check_pwd,
]


def _generate_tips(profile: StudentProfile, s: Scholarship, eligible: bool) -> list[str]:
    tips: list[str] = []
    if eligible:
        if s.deadline:
            tips.append(f"📅 Apply before {s.deadline} — set a reminder!")
        if s.apply_link:
            tips.append(f"🔗 Apply directly at: {s.apply_link}")
        if s.amount:
            tips.append(f"💰 Scholarship value: {s.amount}")
        tips.append("📝 Keep your income certificate and mark-sheets ready for upload.")
    else:
        tips.append("This scholarship doesn't match your current profile.")
        tips.append("Check the eligibility criteria above to see what's different.")
    return tips


def score_scholarship(profile: StudentProfile, s: Scholarship) -> ScholarshipMatch:
    """Score a single scholarship against the student profile."""
    results = [check(profile, s) for check in _ALL_CHECKS]

    total_weight = sum(r.weight for r in results)
    max_possible = 100.0  # 20 + 20 + 20 + 15 + 15 + 10
    # Normalise to 0-100
    match_score = round((total_weight / max_possible) * 100, 1) if max_possible else 0.0
    all_eligible = all(r.eligible for r in results)

    criteria = [
        {"name": r.name, "eligible": r.eligible, "reason": r.reason}
        for r in results
    ]

    tips = _generate_tips(profile, s, all_eligible)

    return ScholarshipMatch(
        scholarship_id=s.id,
        title=s.title,
        provider=s.provider,
        amount=s.amount,
        deadline=s.deadline,
        apply_link=s.apply_link,
        match_score=match_score,
        eligible=all_eligible,
        criteria=criteria,
        tips=tips,
    )


# ---------------------------------------------------------------------------
# Bulk recommendation
# ---------------------------------------------------------------------------

def get_recommendations(
    profile: StudentProfile,
    scholarships: list[Scholarship],
    *,
    eligible_only: bool = False,
    top_n: int | None = None,
) -> list[ScholarshipMatch]:
    """Return scholarships ranked by match score (descending).

    Parameters
    ----------
    eligible_only : bool
        If True, only fully-eligible scholarships are returned.
    top_n : int | None
        If given, cap the result list to the top *n* matches.
    """
    matches = [score_scholarship(profile, s) for s in scholarships if s.is_active]

    if eligible_only:
        matches = [m for m in matches if m.eligible]

    matches.sort(key=lambda m: m.match_score, reverse=True)

    if top_n is not None:
        matches = matches[:top_n]

    return matches
