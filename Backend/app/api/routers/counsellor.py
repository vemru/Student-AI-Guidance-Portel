"""Counsellor API: one grounded answer per question.

``GET``/``PUT`` ``/students/me/profile`` and ``/students/me/preferences`` supply
the saved context; the request body may override any field without changing
the saved rows.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.db import models, schemas
from app.services.counsellor import answer
from app.services.student_context import build_context

router = APIRouter(prefix="/counsellor", tags=["counsellor"])


class CounsellorAskRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=5,
        max_length=2000,
        examples=["I am a diploma student in Gujarat — which B.Tech colleges and scholarships fit me?"],
    )
    profile: Optional[schemas.StudentProfileUpsert] = Field(
        None, description="Optional per-field override of the saved profile"
    )
    preferences: Optional[schemas.StudentPreferencesUpsert] = Field(
        None, description="Optional per-field override of the saved preferences"
    )
    limit: int = Field(5, ge=1, le=20, description="Maximum items per section")


class CriterionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    status: str
    eligible: bool
    reason: str
    missing_inputs: list[str]


class EvidenceView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    source_name: str
    authority: str
    note: str
    url: Optional[str] = None
    verified_at: Optional[datetime] = None
    academic_year: Optional[str] = None


class ScholarshipView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scholarship_id: Optional[int] = None
    title: str
    provider: Optional[str] = None
    amount: Optional[str] = None
    deadline: Optional[str] = None
    apply_link: Optional[str] = None
    status: str
    match_score: float
    why_relevant: list[str]
    criteria: list[CriterionView]
    next_actions: list[str]
    uncertainty: list[str]
    evidence: EvidenceView


class CollegeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    college_id: Optional[int] = None
    name: str
    state: str
    city: str
    courses_offered: Optional[str] = None
    lateral_entry: bool = False
    website: Optional[str] = None
    admission_url: Optional[str] = None
    why_relevant: list[str]
    uncertainty: list[str]
    evidence: EvidenceView


class ExcludedView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scholarship_id: Optional[int] = None
    title: str
    status: str
    reasons: list[str]


class CounsellorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question: str
    profile_summary: str
    missing_profile_fields: list[str]
    data_status: str = Field(
        ...,
        description=(
            "found when the local directory produced any assessed record (offered, "
            "excluded, or college); insufficient_verified_data only when it holds "
            "nothing for this question"
        ),
    )
    live_research_used: bool
    scholarships: list[ScholarshipView]
    colleges: list[CollegeView]
    excluded: list[ExcludedView]
    not_eligible_count: int
    next_actions: list[str]
    uncertainty: list[str]


@router.post("/ask", response_model=CounsellorResponse, summary="Ask the counsellor")
def ask_counsellor(
    payload: CounsellorAskRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Answers a question from the saved profile (overridable per field) using
    only this portal's local directory.

    Every scholarship result carries its deterministic eligibility status and
    the per-criterion reasons; missing inputs are reported as
    `insufficient_verified_data` rather than filled in. Nothing is fetched
    live and no language model is called in this slice, so
    `live_research_used` is always false.
    """
    saved_profile = (
        db.query(models.StudentProfile)
        .filter(models.StudentProfile.user_id == current_user.id)
        .first()
    )
    saved_preferences = (
        db.query(models.StudentPreferences)
        .filter(models.StudentPreferences.user_id == current_user.id)
        .first()
    )
    context = build_context(
        saved_profile=saved_profile,
        saved_preferences=saved_preferences,
        profile_override=payload.profile,
        preferences_override=payload.preferences,
    )
    return answer(payload.question, context, db, limit=payload.limit)
