"""Validated student context (BONUS.md module: ``student_context``).

Merges the saved ``student_profiles`` / ``student_preferences`` rows with any
values supplied in the request. Per field, an override wins only when it is
present and not ``None``; otherwise the saved value stands. A request never
mutates the saved rows.

Nothing here decides eligibility: it produces the inputs the eligibility
module consumes and records which of them are still unknown.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from app.services.eligibility import StudentProfile

PROFILE_FIELDS = (
    "education_level",
    "current_branch",
    "marks_percent",
    "family_income",
    "domicile_state",
    "category",
    "gender",
    "is_pwd",
    "entrance_exam_status",
    "documents_available",
)

PREFERENCE_FIELDS = (
    "budget_limit",
    "preferred_states",
    "preferred_branches",
    "career_goal",
    "hostel_required",
    "college_types",
    "risk_sensitivity",
)

# Profile inputs eligibility can use, in the order they are reported back.
# ``gender`` is intentionally absent: it is reported only when a retrieved
# scheme actually restricts by gender (counsellor.answer), not on every answer.
ELIGIBILITY_INPUTS = (
    "education_level",
    "domicile_state",
    "category",
    "marks_percent",
    "family_income",
    "is_pwd",
)


@dataclass
class Preferences:
    budget_limit: Optional[int] = None
    preferred_states: list[str] = field(default_factory=list)
    preferred_branches: list[str] = field(default_factory=list)
    career_goal: Optional[str] = None
    hostel_required: Optional[bool] = None
    college_types: list[str] = field(default_factory=list)
    risk_sensitivity: Optional[str] = None


@dataclass
class StudentContext:
    profile: StudentProfile
    preferences: Preferences
    missing_fields: list[str]
    entrance_exam_status: list[dict] = field(default_factory=list)
    documents_available: Optional[list[str]] = None
    saved_profile_used: bool = False


def _merge_values(fields: tuple[str, ...], saved: Any, override: Any) -> dict[str, Any]:
    supplied = override.model_dump(exclude_unset=True) if override is not None else {}
    values: dict[str, Any] = {}
    for name in fields:
        value = getattr(saved, name, None) if saved is not None else None
        if name in supplied and supplied[name] is not None:
            value = supplied[name]
        values[name] = value
    return values


def build_context(
    saved_profile: Any = None,
    saved_preferences: Any = None,
    profile_override: Any = None,
    preferences_override: Any = None,
) -> StudentContext:
    """Merge saved rows with request overrides into one validated context."""
    profile_values = _merge_values(PROFILE_FIELDS, saved_profile, profile_override)
    preference_values = _merge_values(PREFERENCE_FIELDS, saved_preferences, preferences_override)

    profile = StudentProfile(
        state=profile_values["domicile_state"],
        category=profile_values["category"],
        education_level=profile_values["education_level"],
        marks_percent=profile_values["marks_percent"],
        family_income=profile_values["family_income"],
        is_pwd=profile_values["is_pwd"],
        gender=profile_values["gender"],
    )

    preferences = Preferences(
        budget_limit=preference_values["budget_limit"],
        preferred_states=list(preference_values["preferred_states"] or []),
        preferred_branches=list(preference_values["preferred_branches"] or []),
        career_goal=preference_values["career_goal"],
        hostel_required=preference_values["hostel_required"],
        college_types=list(preference_values["college_types"] or []),
        risk_sensitivity=preference_values["risk_sensitivity"],
    )

    return StudentContext(
        profile=profile,
        preferences=preferences,
        missing_fields=[name for name in ELIGIBILITY_INPUTS if profile_values[name] is None],
        entrance_exam_status=[
            dict(entry) for entry in (profile_values["entrance_exam_status"] or [])
        ],
        documents_available=profile_values["documents_available"],
        saved_profile_used=saved_profile is not None,
    )
