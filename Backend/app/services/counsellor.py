"""Counsellor orchestration module.

Interface: ``answer(question, context, db, limit=5) -> CounsellingAnswer``

This slice is deliberately local and deterministic:

- Retrieval reads only this portal's own database. No web research, no
  embedding provider and no LLM call happen here, so every statement in the
  answer traces back to a stored row. ``live_research_used`` stays False until
  the research and verification modules exist.
- Eligibility comes only from ``app.services.eligibility``. Question wording
  and preferences may reorder results; they can never change a status
  (PRD.md product principles 2 and 4, THREAT_MODEL.md non-negotiable rules).
- Every material claim carries an ``EvidenceReference`` that admits it is
  unverified, and an empty directory produces an explicit
  ``insufficient_verified_data`` answer instead of a plausible guess.

Seams for later slices: ``live_research_used``/``EvidenceReference`` (live
research and verification), ``_CRITERION_CHECKS`` in the eligibility module
(pathway and admission criteria), and the per-scheme ``criteria`` list (which
the answer composer will hand to an LLM as read-only material).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

from sqlalchemy.orm import Session

from app.db import models
from app.services.eligibility import (
    EligibilityAssessment,
    EligibilityStatus,
    evaluate,
)
from app.services.evidence import (
    LOCAL_DIRECTORY_KIND,
    UNVERIFIED_DIRECTORY_CAVEAT,
    EvidenceReference,
    ResolvedOpportunity,
    local_directory_record,
    resolution_reference,
    resolve_many,
)
from app.services.recommendation import status_rank
from app.services.student_context import StudentContext

DATA_FOUND = "found"
DATA_INSUFFICIENT = "insufficient_verified_data"

_MAX_DIRECTORY_ROWS = 200   # bounded local scan per request
_MAX_EXCLUDED_ITEMS = 3
_MAX_QUESTION_TOKENS = 8
_MAX_UNCERTAINTY_PER_ITEM = 4

_STOPWORDS = frozenset(
    """
    about after again against also and any are because been before being below
    between both but can cannot could did does doing down during each either
    few for from further had has have having here how into its itself just
    might more most much must need needs neither nor not now off once only
    other ought ours ourselves out over own same should some such than that
    the their theirs them themselves then there these they this those through
    under until very was were what when where which while who whom why will
    with would your yours yourself please help give tell list find best good
    better want wants
    """.split()
)

# Course-text keywords per education level. Used to keep retrieval relevant;
# never used to decide an eligibility status.
_LEVEL_COURSE_KEYWORDS = {
    "diploma": ("diploma", "lateral"),
    "ug": (
        "b.tech", "b.e", "b.sc", "bsc", "bca", "bba", "b.com", "b.a",
        "bachelor", "undergraduate",
    ),
    "pg": (
        "m.tech", "m.e", "m.sc", "msc", "mca", "mba", "m.com",
        "master", "postgraduate",
    ),
}
_LEVEL_ALIASES = {
    "undergraduate": "ug",
    "bachelor": "ug",
    "b.tech": "ug",
    "be": "ug",
    "bsc": "ug",
    "postgraduate": "pg",
    "master": "pg",
    "m.tech": "pg",
    "mba": "pg",
}

_PREFERENCE_LIMITS = (
    ("budget", "No fee data is stored yet, so your budget preference was not applied."),
    ("hostel", "No hostel data is stored yet, so your hostel requirement was not applied."),
    ("college_type", "No college-type field is stored yet, so college type was not applied."),
    ("risk", "No community-experience data exists yet, so risk sensitivity was not applied."),
)


# --- answer value objects ---------------------------------------------------

@dataclass
class CounsellorCriterion:
    name: str
    status: str
    eligible: bool
    reason: str
    missing_inputs: list[str]
    is_verified: bool = False


@dataclass
class CounsellorScholarship:
    scholarship_id: Optional[int]
    title: str
    provider: Optional[str]
    amount: Optional[str]
    deadline: Optional[str]
    apply_link: Optional[str]
    status: str
    match_score: float
    why_relevant: list[str]
    criteria: list[CounsellorCriterion]
    next_actions: list[str]
    uncertainty: list[str]
    evidence: EvidenceReference
    is_verified: bool = False


@dataclass
class CounsellorCollege:
    college_id: Optional[int]
    name: str
    state: str
    city: str
    courses_offered: Optional[str]
    lateral_entry: bool
    website: Optional[str]
    admission_url: Optional[str]
    why_relevant: list[str]
    uncertainty: list[str]
    evidence: EvidenceReference
    is_verified: bool = False


@dataclass
class ExcludedOpportunity:
    """A record whose criteria decided against the student, with the reasons."""

    scholarship_id: Optional[int]
    title: str
    status: str
    reasons: list[str]


@dataclass
class CounsellingAnswer:
    question: str
    profile_summary: str
    missing_profile_fields: list[str]
    data_status: str
    live_research_used: bool
    scholarships: list[CounsellorScholarship] = field(default_factory=list)
    colleges: list[CounsellorCollege] = field(default_factory=list)
    excluded: list[ExcludedOpportunity] = field(default_factory=list)
    not_eligible_count: int = 0
    next_actions: list[str] = field(default_factory=list)
    uncertainty: list[str] = field(default_factory=list)


# --- ordering signals (never decisions) ------------------------------------

def _question_keywords(question: str) -> list[str]:
    """Words from the question, used for ordering only."""
    picked: list[str] = []
    for raw in re.findall(r"[a-z0-9.]+", question.lower()):
        token = raw.strip(".")
        if len(token) < 4 or token in _STOPWORDS or token in picked:
            continue
        picked.append(token)
        if len(picked) >= _MAX_QUESTION_TOKENS:
            break
    return picked


def _preference_tokens(context: StudentContext) -> list[str]:
    tokens: list[str] = []
    for value in (
        *context.preferences.preferred_branches,
        context.preferences.career_goal,
    ):
        if not value:
            continue
        for raw in re.findall(r"[a-z0-9.]+", value.lower()):
            token = raw.strip(".")
            if len(token) >= 4 and token not in _STOPWORDS and token not in tokens:
                tokens.append(token)
    return tokens[:_MAX_QUESTION_TOKENS]


def _matches(text: Optional[str], tokens: Sequence[str]) -> list[str]:
    if not text:
        return []
    lowered = text.lower()
    return [token for token in tokens if token in lowered]


def _scheme_text(scholarship: models.Scholarship) -> str:
    return " ".join(
        part
        for part in (
            scholarship.title,
            scholarship.description,
            scholarship.provider,
        )
        if part
    )


def _college_text(college: models.College) -> str:
    return " ".join(
        part
        for part in (
            college.name,
            college.courses_offered,
            college.eligibility_notes,
            college.entrance_exams,
        )
        if part
    )


# --- profile / preference reporting ----------------------------------------

def _profile_summary(context: StudentContext) -> str:
    profile = context.profile
    parts = [
        f"{profile.education_level} student" if profile.education_level else "Student",
    ]
    parts.append(f"from {profile.state}" if profile.state else "domicile state not stated")
    parts.append(
        f"category {profile.category}" if profile.category else "category not stated"
    )
    parts.append(
        f"marks {profile.marks_percent}%"
        if profile.marks_percent is not None
        else "marks not stated"
    )
    parts.append(
        f"family income ₹{profile.family_income:,}/yr"
        if profile.family_income is not None
        else "family income not stated"
    )
    if profile.is_pwd is None:
        parts.append("PWD status not stated")
    else:
        parts.append("PWD: yes" if profile.is_pwd else "PWD: no")
    if context.entrance_exam_status:
        exams = "; ".join(
            f"{entry.get('exam')}: {entry.get('status')}"
            for entry in context.entrance_exam_status
            if entry.get("exam")
        )
        if exams:
            parts.append(f"entrance exams — {exams}")
    parts.append(_preferences_summary(context))
    return ", ".join(parts)


def _preferences_summary(context: StudentContext) -> str:
    preferences = context.preferences
    described: list[str] = []
    if preferences.preferred_states:
        described.append(f"prefers {', '.join(preferences.preferred_states)}")
    if preferences.preferred_branches:
        described.append(f"branches: {', '.join(preferences.preferred_branches)}")
    if preferences.career_goal:
        described.append(f"goal: {preferences.career_goal}")
    if not described:
        return "no preferences saved"
    return "preferences — " + "; ".join(described)


def _preference_limits(context: StudentContext) -> list[str]:
    preferences = context.preferences
    active = {
        "budget": preferences.budget_limit is not None,
        "hostel": preferences.hostel_required is not None,
        "college_type": bool(preferences.college_types),
        "risk": preferences.risk_sensitivity is not None,
    }
    return [note for key, note in _PREFERENCE_LIMITS if active[key]]


# --- scholarships ----------------------------------------------------------

def _criterion_views(assessment: EligibilityAssessment) -> list[CounsellorCriterion]:
    return [
        CounsellorCriterion(
            name=criterion.name,
            status=criterion.status.value,
            eligible=criterion.eligible,
            reason=criterion.reason,
            missing_inputs=list(criterion.missing_inputs),
            is_verified=criterion.is_verified,
        )
        for criterion in assessment.criteria
    ]


def _why_relevant(
    assessment: EligibilityAssessment,
    question_hits: Sequence[str],
    preference_hits: Sequence[str],
) -> list[str]:
    reasons = [
        criterion.reason
        for criterion in assessment.criteria
        if criterion.status is EligibilityStatus.ELIGIBLE
    ]
    if question_hits:
        reasons.append(f"Matches your question wording ({', '.join(question_hits)})")
    if preference_hits:
        reasons.append(f"Matches your saved preferences ({', '.join(preference_hits)})")
    return reasons


def _scholarship_actions(
    scholarship: models.Scholarship,
    assessment: EligibilityAssessment,
    context: StudentContext,
) -> list[str]:
    actions: list[str] = []

    if assessment.status is EligibilityStatus.ELIGIBLE:
        if scholarship.apply_link:
            window = f" before {scholarship.deadline}" if scholarship.deadline else ""
            actions.append(f"Apply at {scholarship.apply_link}{window}")
        else:
            actions.append("Find the official application portal before the cycle closes.")
    else:
        for missing in assessment.missing_inputs:
            if missing.startswith("scheme."):
                field_name = missing.split(".", 1)[1].replace("_", " ")
                actions.append(
                    f"This scholarship record does not state a {field_name}; "
                    "it needs verification before it can be offered."
                )
            elif missing.startswith("pathway."):
                # Pathway-side gap: official rules/notice unstated, not a student profile field.
                # Must never produce an "Add your X" action for the student.
                pass
            else:
                actions.append(f"Add your {missing.replace('_', ' ')} to get a definite answer.")

    if (
        scholarship.max_family_income is not None
        and scholarship.max_family_income != "unlimited"
        and context.documents_available is not None
        and "income_certificate" not in context.documents_available
    ):
        actions.append("Keep an income certificate ready — this scheme has an income limit.")

    return actions[:3]


def _scholarship_uncertainty(
    scholarship: models.Scholarship,
    assessment: EligibilityAssessment,
    evidence: EvidenceReference,
) -> list[str]:
    notes: list[str] = []
    for criterion in assessment.undecided:
        needs = ", ".join(criterion.missing_inputs) or "missing data"
        notes.append(f"Not verified — {criterion.name}: needs {needs}")
    if scholarship.deadline:
        notes.append(
            f"Deadline recorded as {scholarship.deadline}; confirm the current cycle "
            "on the official portal."
        )
    notes.append(evidence.note if evidence.kind != LOCAL_DIRECTORY_KIND else UNVERIFIED_DIRECTORY_CAVEAT)
    return notes[:_MAX_UNCERTAINTY_PER_ITEM]


def _scholarship_evidence(
    scholarship: models.Scholarship, resolved: ResolvedOpportunity
) -> EvidenceReference:
    return resolution_reference(resolved) or local_directory_record(
        source_name="local scholarship directory", url=scholarship.apply_link
    )


def _scholarship_view(
    resolved: ResolvedOpportunity,
    assessment: EligibilityAssessment,
    context: StudentContext,
    question_tokens: Sequence[str],
    preference_tokens: Sequence[str],
) -> CounsellorScholarship:
    scholarship = resolved.view
    evidence = _scholarship_evidence(scholarship.row, resolved)
    text = _scheme_text(scholarship)
    return CounsellorScholarship(
        scholarship_id=scholarship.id,
        title=scholarship.title,
        provider=scholarship.provider,
        amount=scholarship.amount,
        deadline=scholarship.deadline,
        apply_link=scholarship.apply_link,
        status=assessment.status.value,
        match_score=assessment.score,
        why_relevant=_why_relevant(
            assessment,
            _matches(text, question_tokens),
            _matches(text, preference_tokens),
        ),
        criteria=_criterion_views(assessment),
        next_actions=_scholarship_actions(scholarship, assessment, context),
        uncertainty=_scholarship_uncertainty(scholarship, assessment, evidence),
        evidence=evidence,
        is_verified=resolved.verified,
    )


def _excluded_view(resolved: ResolvedOpportunity, assessment: EligibilityAssessment):
    return ExcludedOpportunity(
        scholarship_id=resolved.subject_id,
        title=resolved.view.title,
        status=assessment.status.value,
        reasons=[criterion.reason for criterion in assessment.failed],
    )


def _scholarship_section(
    db: Session, context: StudentContext, tokens: Sequence[str], academic_year: Optional[str] = None
):
    rows = (
        db.query(models.Scholarship)
        .filter(models.Scholarship.is_active.is_(True))
        .limit(_MAX_DIRECTORY_ROWS)
        .all()
    )
    resolved_rows = resolve_many(
        db, rows, subject_type="scholarship", academic_year=academic_year
    )
    assessed = [(rv, evaluate(context.profile, rv.view)) for rv in resolved_rows]

    offered = [(rv, a) for rv, a in assessed if a.status is not EligibilityStatus.NOT_ELIGIBLE]
    refused = [(rv, a) for rv, a in assessed if a.status is EligibilityStatus.NOT_ELIGIBLE]

    offered.sort(
        key=lambda pair: (
            status_rank(pair[1].status.value),
            -pair[1].score,
            -len(_matches(_scheme_text(pair[0].view), tokens)),
            pair[0].subject_id or 0,
        )
    )
    refused.sort(key=lambda pair: (-pair[1].score, pair[0].subject_id or 0))

    return offered, refused


# --- colleges --------------------------------------------------------------

def _level_key(level: Optional[str]) -> Optional[str]:
    if not level:
        return None
    key = level.strip().lower()
    key = _LEVEL_ALIASES.get(key, key)
    return key if key in _LEVEL_COURSE_KEYWORDS else None


def _college_matches_level(college: models.College, level_key: Optional[str]) -> Optional[bool]:
    """True/False when the directory text supports the check, None when it does not."""
    if level_key is None:
        return None
    courses = (college.courses_offered or "").lower()
    if not courses:
        return None
    if any(keyword in courses for keyword in _LEVEL_COURSE_KEYWORDS[level_key]):
        return True
    if level_key == "diploma" and college.lateral_entry:
        return True
    return False


def _state_order(context: StudentContext) -> list[str]:
    order: list[str] = []
    for state in (*context.preferences.preferred_states, context.profile.state):
        if state and state not in order:
            order.append(state)
    return order


def _college_why(
    college: models.College,
    context: StudentContext,
    question_hits: Sequence[str],
    preference_hits: Sequence[str],
) -> list[str]:
    reasons: list[str] = []
    if college.state in context.preferences.preferred_states:
        reasons.append(f"In your preferred state ({college.state})")
    elif college.state and college.state == context.profile.state:
        reasons.append(f"In your domicile state ({college.state})")
    if college.courses_offered:
        reasons.append(f"Directory courses: {college.courses_offered}")
    if college.lateral_entry:
        reasons.append("Lateral entry listed for diploma holders")
    if question_hits:
        reasons.append(f"Matches your question wording ({', '.join(question_hits)})")
    if preference_hits:
        reasons.append(f"Matches your saved preferences ({', '.join(preference_hits)})")
    return reasons


def _college_uncertainty(
    college: models.College, level_checked: Optional[bool], evidence: EvidenceReference
) -> list[str]:
    notes: list[str] = []
    if college.lateral_entry:
        notes.append(
            "Lateral entry is listed in the directory record; the applicable year's "
            "rules and seats must be confirmed with the counselling authority."
        )
    else:
        notes.append("Lateral entry is not listed for this college in the local directory.")
    if level_checked is None:
        notes.append(
            "The directory does not describe courses for this education level, so "
            "level relevance could not be checked."
        )
    notes.append(evidence.note if evidence.kind != LOCAL_DIRECTORY_KIND else UNVERIFIED_DIRECTORY_CAVEAT)
    return notes


def _college_view(
    resolved: ResolvedOpportunity,
    level_checked: Optional[bool],
    context: StudentContext,
    question_tokens: Sequence[str],
    preference_tokens: Sequence[str],
) -> CounsellorCollege:
    college = resolved.view
    evidence = resolution_reference(resolved) or local_directory_record(
        source_name="local college directory",
        url=college.admission_url or college.website,
    )
    text = _college_text(college)
    return CounsellorCollege(
        college_id=college.id,
        name=college.name,
        state=college.state,
        city=college.city,
        courses_offered=college.courses_offered,
        lateral_entry=bool(college.lateral_entry),
        website=college.website,
        admission_url=college.admission_url,
        why_relevant=_college_why(
            college,
            context,
            _matches(text, question_tokens),
            _matches(text, preference_tokens),
        ),
        uncertainty=_college_uncertainty(college, level_checked, evidence),
        evidence=evidence,
        is_verified=resolved.verified,
    )


@dataclass
class CollegeSection:
    """College results plus what the deterministic filters removed, so the
    answer can disclose the restriction instead of implying a full directory."""

    colleges: list[CounsellorCollege]
    states_limited_to: list[str]
    level_filtered_count: int
    uncheckable_level: bool


def _college_section(
    db: Session,
    context: StudentContext,
    question_tokens: Sequence[str],
    preference_tokens: Sequence[str],
    academic_year: Optional[str] = None,
) -> CollegeSection:
    order = _state_order(context)
    query = db.query(models.College).filter(
        # Explicit "recognised as false" rows are dropped; unknown stays in.
        (models.College.is_recognized.is_(None)) | (models.College.is_recognized.is_(True))
    )
    if order:
        query = query.filter(models.College.state.in_(order))
    rows = query.order_by(models.College.name).limit(_MAX_DIRECTORY_ROWS).all()
    resolved_rows = resolve_many(db, rows, subject_type="college", academic_year=academic_year)

    level_key = _level_key(context.profile.education_level)
    kept: list[tuple[ResolvedOpportunity, Optional[bool]]] = []
    uncheckable_level = False
    level_filtered = 0
    for rv in resolved_rows:
        verdict = _college_matches_level(rv.view, level_key)
        if verdict is None:
            uncheckable_level = True
        elif verdict is False:
            level_filtered += 1
            continue
        kept.append((rv, verdict))

    tokens = [*question_tokens, *preference_tokens]

    def sort_key(pair: tuple[ResolvedOpportunity, Optional[bool]]):
        college = pair[0].view
        rank = order.index(college.state) if college.state in order else len(order)
        return (
            rank,
            -len(_matches(_college_text(college), tokens)),
            college.name or "",
        )

    kept.sort(key=sort_key)
    views = [
        _college_view(rv, verdict, context, question_tokens, preference_tokens)
        for rv, verdict in kept
    ]
    return CollegeSection(
        colleges=views,
        states_limited_to=order,
        level_filtered_count=level_filtered,
        uncheckable_level=uncheckable_level,
    )


# --- public API ------------------------------------------------------------

def answer(
    question: str,
    context: StudentContext,
    db: Session,
    *,
    limit: int = 5,
    academic_year: Optional[str] = None,
) -> CounsellingAnswer:
    """Build one grounded answer from the local directory plus verified facts.

    ``academic_year`` selects year-specific verified facts; without it only
    cycle-independent facts override stored directory fields.
    """
    question_tokens = _question_keywords(question)
    preference_tokens = _preference_tokens(context)
    offered, refused = _scholarship_section(
        db, context, [*question_tokens, *preference_tokens], academic_year=academic_year
    )
    college_section = _college_section(
        db, context, question_tokens, preference_tokens, academic_year=academic_year
    )
    colleges = college_section.colleges

    # Gender is only a missing input when a retrieved scheme restricts by it.
    # Listing it on every answer would ask for sensitive data unnecessarily.
    missing_fields = list(context.missing_fields)
    if any("gender" in assessment.missing_inputs for _, assessment in offered):
        if "gender" not in missing_fields:
            missing_fields.append("gender")

    scholarships = [
        _scholarship_view(resolved, assessment, context, question_tokens, preference_tokens)
        for resolved, assessment in offered[:limit]
    ]
    excluded = [
        _excluded_view(resolved, assessment) for resolved, assessment in refused[:_MAX_EXCLUDED_ITEMS]
    ]

    # Excluded records are found data too: the directory answered "not
    # eligible" from stored fields. Only an empty directory is insufficient.
    data_status = (
        DATA_FOUND if (scholarships or colleges or excluded) else DATA_INSUFFICIENT
    )

    next_actions: list[str] = []
    if scholarships:
        next_actions.extend(scholarships[0].next_actions[:2])
    for missing in missing_fields:
        next_actions.append(
            f"Add your {missing.replace('_', ' ')} to your profile for a definite answer."
        )
    if not colleges and context.profile.state:
        next_actions.append(
            "No college record matched your state and level in the local directory; "
            "ask an administrator to add the colleges you are considering."
        )
    next_actions.append(
        "Confirm admission and scholarship rules for the applicable academic year on "
        "the official portal before acting."
    )

    uncertainty = [
        "This answer used only this portal's local directory; no live research and no "
        "language model were used in this request.",
        "Question wording and preferences can never change an eligibility status, marks, "
        "income, category or education level; their effect is limited to ordering and to "
        "the state/level restrictions on the college list disclosed here.",
    ]
    if college_section.states_limited_to:
        uncertainty.append(
            "College results were limited to your stated states "
            f"({', '.join(college_section.states_limited_to)}); college records from other "
            "states are not shown."
        )
    if college_section.level_filtered_count:
        uncertainty.append(
            f"{college_section.level_filtered_count} college record(s) were excluded "
            "because their courses do not cover your education level."
        )
    if data_status is DATA_INSUFFICIENT:
        uncertainty.append(
            "No verified data found in the local directory for this question."
        )
    if refused:
        uncertainty.append(
            f"{len(refused)} scholarship record(s) were excluded because a criterion is "
            "decided not eligible for your stated profile."
        )
    if college_section.uncheckable_level:
        uncertainty.append(
            "Some college records do not state courses for your education level, so "
            "their relevance could not be checked."
        )
    uncertainty.extend(_preference_limits(context))
    uncertainty.append(
        "Stored directory records are not live-verified; deadlines, fees and rules "
        "change every cycle."
    )

    return CounsellingAnswer(
        question=question,
        profile_summary=_profile_summary(context),
        missing_profile_fields=list(missing_fields),
        data_status=data_status,
        live_research_used=False,
        scholarships=scholarships,
        colleges=colleges[:limit],
        excluded=excluded,
        not_eligible_count=len(refused),
        next_actions=next_actions[:5],
        uncertainty=uncertainty,
    )
