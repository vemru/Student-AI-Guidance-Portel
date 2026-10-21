"""Scholarship recommendation layer.

Keeps the pre-existing public interface (``StudentProfile``,
``score_scholarship``, ``get_recommendations``, ``ScholarshipMatch``) and now
delegates every decision to the deterministic eligibility module, so each
result carries a per-criterion status alongside the legacy boolean.

Ranking rule: status first (eligible → potentially eligible → insufficient
data → not eligible), then match score, then scholarship id. Retrieval order
and question keywords may reorder results; they never change a status.

``eligible`` means decided-eligible: a scholarship with an unverified
criterion is reported as ``potentially_eligible`` or
``insufficient_verified_data`` and is never phrased as one the student can
apply for (planning-files/PRD.md, "Answer contract").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.db.models import Scholarship
from app.services.eligibility import (
    EligibilityAssessment,
    EligibilityStatus,
    StudentProfile,
    evaluate,
)
from app.services.evidence import UNVERIFIED_DIRECTORY_CAVEAT

__all__ = [
    "StudentProfile",
    "ScholarshipMatch",
    "score_scholarship",
    "get_recommendations",
    "status_rank",
]

# Decided-eligible first; decided-no last. Unverified outcomes sit between,
# because the student may still qualify.
_STATUS_RANK = {
    EligibilityStatus.ELIGIBLE: 0,
    EligibilityStatus.POTENTIALLY_ELIGIBLE: 1,
    EligibilityStatus.INSUFFICIENT_VERIFIED_DATA: 2,
    EligibilityStatus.NOT_ELIGIBLE: 3,
}


@dataclass
class ScholarshipMatch:
    scholarship_id: int
    title: str
    provider: Optional[str]
    amount: Optional[str]
    deadline: Optional[str]
    apply_link: Optional[str]
    match_score: float          # 0–100
    eligible: bool              # True only when every criterion is decided and passes
    criteria: list[dict] = field(default_factory=list)
    tips: list[str] = field(default_factory=list)
    # Fail-safe default: a match never claims eligibility unless assessment said so.
    status: str = EligibilityStatus.INSUFFICIENT_VERIFIED_DATA.value
    # True only when at least one current verified fact from an official
    # source backs this scheme; False means "unverified portal directory".
    is_verified: bool = False


def status_rank(status: str) -> int:
    """Sort key for a status value; unknown values sort last."""
    try:
        return _STATUS_RANK[EligibilityStatus(status)]
    except ValueError:
        return len(_STATUS_RANK)


def _generate_tips(scholarship: Scholarship, assessment: EligibilityAssessment) -> list[str]:
    tips: list[str] = []
    if assessment.eligible:
        if scholarship.deadline:
            tips.append(f"📅 Apply before {scholarship.deadline} — set a reminder!")
        if scholarship.apply_link:
            tips.append(f"🔗 Apply directly at: {scholarship.apply_link}")
        if scholarship.amount:
            tips.append(f"💰 Scholarship value: {scholarship.amount}")
        tips.append("📝 Keep income certificate and mark-sheets ready for upload.")
    elif assessment.status is EligibilityStatus.POTENTIALLY_ELIGIBLE:
        tips.append("You meet every requirement we could check.")
        for missing in assessment.missing_inputs:
            tips.append(f"Provide your {missing.replace('_', ' ')} for a final answer.")
    elif assessment.status is EligibilityStatus.INSUFFICIENT_VERIFIED_DATA:
        tips.append("We cannot decide this scholarship with the data available.")
        for missing in assessment.missing_inputs:
            tips.append(f"Missing: {missing.replace('_', ' ')}.")
    else:
        tips.append("Scholarship does not match the current profile.")
        tips.append("Review the eligibility criteria above for details.")

    # Every unverified scheme carries the directory caveat wherever it is
    # shown, so a "you can apply" reading is never left uncaveated.
    if not getattr(scholarship, "is_verified", False):
        tips.append(f"⚠️ {UNVERIFIED_DIRECTORY_CAVEAT}")
    return tips


def score_scholarship(profile: StudentProfile, scholarship: Scholarship) -> ScholarshipMatch:
    """Assesses a single scholarship against the student profile."""
    assessment = evaluate(profile, scholarship)

    criteria = [
        {
            "name": criterion.name,
            "eligible": criterion.eligible,
            "reason": criterion.reason,
            "status": criterion.status.value,
            "missing_inputs": criterion.missing_inputs,
            "is_verified": criterion.is_verified,
        }
        for criterion in assessment.criteria
    ]

    return ScholarshipMatch(
        scholarship_id=scholarship.id,
        title=scholarship.title,
        provider=scholarship.provider,
        amount=scholarship.amount,
        deadline=scholarship.deadline,
        apply_link=scholarship.apply_link,
        match_score=assessment.score,
        eligible=assessment.eligible,
        criteria=criteria,
        tips=_generate_tips(scholarship, assessment),
        status=assessment.status.value,
        is_verified=bool(getattr(scholarship, "is_verified", False)),
    )


def get_recommendations(
    profile: StudentProfile,
    scholarships: list[Scholarship],
    *,
    eligible_only: bool = False,
    top_n: int | None = None,
) -> list[ScholarshipMatch]:
    """Returns scholarship matches, decided-eligible first.

    Parameters
    ----------
    eligible_only : bool
        If True, only decided-eligible scholarships are returned. Undecided
        matches (`potentially_eligible`, `insufficient_verified_data`) are
        excluded, because the student cannot be told they may apply.
    top_n : int | None
        If given, caps the result list to the top *n* matches.
    """
    matches = [score_scholarship(profile, s) for s in scholarships if s.is_active]

    if eligible_only:
        matches = [m for m in matches if m.eligible]

    matches.sort(key=lambda m: (status_rank(m.status), -m.match_score, m.scholarship_id or 0))

    if top_n is not None:
        matches = matches[:top_n]

    return matches
