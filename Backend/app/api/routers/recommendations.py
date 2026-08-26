"""
Recommendation & AI Guidance API Router.

Endpoints:
- POST /recommendations          → Ranked scholarship matches for a student profile
- POST /recommendations/guidance → AI-powered personalised student guidance
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.db import models
from app.services.ai_guidance import generate_guidance
from app.services.recommendation import (
    StudentProfile,
    get_recommendations,
)

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class StudentProfileInput(BaseModel):
    """The student fills in these fields to get personalised results."""
    state: str = Field(..., examples=["Gujarat"], description="Domicile state")
    category: str = Field(..., examples=["OBC"], description="SC / ST / OBC / General / EWS / Minority")
    education_level: str = Field(..., examples=["Diploma"], description="Diploma / UG / PG / Class 11-12")
    marks_percent: float = Field(0.0, ge=0, le=100, examples=[72.5], description="Latest academic percentage")
    family_income: Optional[int] = Field(None, ge=0, examples=[450000], description="Annual family income in INR")
    is_pwd: bool = Field(False, description="Person with Disability")


class CriterionDetail(BaseModel):
    name: str
    eligible: bool
    reason: str


class ScholarshipMatchResponse(BaseModel):
    scholarship_id: int
    title: str
    provider: Optional[str] = None
    amount: Optional[str] = None
    deadline: Optional[str] = None
    apply_link: Optional[str] = None
    match_score: float
    eligible: bool
    criteria: list[CriterionDetail]
    tips: list[str]


class RecommendationResponse(BaseModel):
    student_summary: str
    total_scholarships_scanned: int
    eligible_count: int
    results: list[ScholarshipMatchResponse]


class GuidanceRequest(BaseModel):
    """Student profile plus a free-text question."""
    profile: StudentProfileInput
    question: str = Field(
        ...,
        min_length=5,
        examples=["Which scholarships should I apply for first?"],
        description="The student's question or topic they need guidance on",
    )


class GuidanceResponse(BaseModel):
    response: str
    ai_powered: bool
    provider: str
    top_matches_used: int


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("", response_model=RecommendationResponse, summary="Get scholarship recommendations")
def recommend_scholarships(
    payload: StudentProfileInput,
    eligible_only: bool = Query(False, description="Return only fully eligible scholarships"),
    top_n: Optional[int] = Query(None, ge=1, le=50, description="Limit results to top N"),
    db: Session = Depends(get_db),
):
    """
    Accepts a student profile and returns all active scholarships ranked by
    match score.  Each result includes a per-criterion eligibility breakdown
    and actionable tips.
    """
    profile = StudentProfile(
        state=payload.state,
        category=payload.category,
        education_level=payload.education_level,
        marks_percent=payload.marks_percent,
        family_income=payload.family_income,
        is_pwd=payload.is_pwd,
    )

    all_scholarships = db.query(models.Scholarship).all()
    matches = get_recommendations(
        profile, all_scholarships,
        eligible_only=eligible_only,
        top_n=top_n,
    )

    eligible_count = sum(1 for m in matches if m.eligible)

    income_str = f"₹{payload.family_income:,}/yr" if payload.family_income else "not provided"
    summary = (
        f"{payload.education_level} student from {payload.state}, "
        f"{payload.category} category, {payload.marks_percent}% marks, "
        f"family income {income_str}, PWD: {'Yes' if payload.is_pwd else 'No'}"
    )

    return RecommendationResponse(
        student_summary=summary,
        total_scholarships_scanned=len(all_scholarships),
        eligible_count=eligible_count,
        results=[
            ScholarshipMatchResponse(
                scholarship_id=m.scholarship_id,
                title=m.title,
                provider=m.provider,
                amount=m.amount,
                deadline=m.deadline,
                apply_link=m.apply_link,
                match_score=m.match_score,
                eligible=m.eligible,
                criteria=[CriterionDetail(**c) for c in m.criteria],
                tips=m.tips,
            )
            for m in matches
        ],
    )


@router.post("/guidance", response_model=GuidanceResponse, summary="AI-powered student guidance")
async def get_ai_guidance(
    payload: GuidanceRequest,
    db: Session = Depends(get_db),
):
    """
    Sends the student's profile and question to the AI guidance engine.
    Returns a detailed, personalised response with scholarship advice,
    career tips, and next steps.

    Uses Google Gemini when an API key is configured; otherwise falls back
    to a rich template-based response.
    """
    profile = StudentProfile(
        state=payload.profile.state,
        category=payload.profile.category,
        education_level=payload.profile.education_level,
        marks_percent=payload.profile.marks_percent,
        family_income=payload.profile.family_income,
        is_pwd=payload.profile.is_pwd,
    )

    # Get scholarship matches to feed into the AI prompt
    all_scholarships = db.query(models.Scholarship).all()
    matches = get_recommendations(profile, all_scholarships, top_n=5)

    result = await generate_guidance(profile, payload.question, matches)

    return GuidanceResponse(
        response=result["response"],
        ai_powered=result["ai_powered"],
        provider=result["provider"],
        top_matches_used=len(matches),
    )
