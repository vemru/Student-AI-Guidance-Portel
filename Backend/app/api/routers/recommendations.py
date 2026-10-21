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
from app.db.schemas import Gender
from app.services.ai_guidance import generate_guidance
from app.services.evidence import resolve_many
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
    gender: Optional[Gender] = Field(
        None,
        examples=["female"],
        description="female / male / other; omit if not stated",
    )


class CriterionDetail(BaseModel):
    name: str
    eligible: bool
    reason: str
    status: str = Field("insufficient_verified_data", description="eligible / potentially_eligible / not_eligible / insufficient_verified_data")
    missing_inputs: list[str] = Field(default_factory=list, description="Inputs needed to decide this criterion")
    is_verified: bool = Field(False, description="True only when this criterion is backed by an official verified fact")


class ScholarshipMatchResponse(BaseModel):
    scholarship_id: int
    title: str
    provider: Optional[str] = None
    amount: Optional[str] = None
    deadline: Optional[str] = None
    apply_link: Optional[str] = None
    match_score: float
    eligible: bool
    status: str = Field("insufficient_verified_data", description="Overall eligibility status")
    is_verified: bool = Field(
        False,
        description=(
            "True only when at least one current verified fact from an official "
            "source backs this scheme; false means the criteria come from the "
            "unverified portal directory"
        ),
    )
    criteria: list[CriterionDetail]
    tips: list[str]


class RecommendationResponse(BaseModel):
    student_summary: str
    total_scholarships_scanned: int
    eligible_count: int
    status_counts: dict[str, int] = Field(default_factory=dict, description="Result counts per status")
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
    eligible_only: bool = Query(False, description="Return only decided-eligible scholarships"),
    top_n: Optional[int] = Query(None, ge=1, le=50, description="Limit results to top N"),
    db: Session = Depends(get_db),
):
    """
    Accepts a student profile and returns all active scholarships ranked by
    eligibility status and match score.  Each result includes a per-criterion
    eligibility breakdown with its own status, and actionable tips.

    `eligible` is true only when every criterion could be decided and passed.
    A scholarship whose criteria need data the profile does not provide is
    reported as `potentially_eligible` or `insufficient_verified_data` with
    the missing inputs listed — never as one the student can apply for.
    """
    profile = StudentProfile(
        state=payload.state,
        category=payload.category,
        education_level=payload.education_level,
        marks_percent=payload.marks_percent,
        family_income=payload.family_income,
        is_pwd=payload.is_pwd,
        gender=payload.gender,
    )

    all_scholarships = db.query(models.Scholarship).all()
    # Read seam: verified facts (official sources) override stored directory
    # fields before scoring; rows without facts score exactly as before.
    resolved = resolve_many(db, all_scholarships, subject_type="scholarship")
    matches = get_recommendations(
        profile, [rv.view for rv in resolved],
        eligible_only=eligible_only,
        top_n=top_n,
    )

    eligible_count = sum(1 for m in matches if m.eligible)

    status_counts: dict[str, int] = {}
    for match in matches:
        status_counts[match.status] = status_counts.get(match.status, 0) + 1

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
        status_counts=status_counts,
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
                status=m.status,
                is_verified=m.is_verified,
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

    Retrieval is eligible-first: rule-scored matches are ranked with
    eligible scholarships before partial ones, then boosted by semantic
    similarity to the question. Only the question text is sent to the
    embedding API (never income/category/PWD on the free tier).
    """
    import asyncio

    from app.core.config import settings
    from app.services import embeddings as emb

    profile = StudentProfile(
        state=payload.profile.state,
        category=payload.profile.category,
        education_level=payload.profile.education_level,
        marks_percent=payload.profile.marks_percent,
        family_income=payload.profile.family_income,
        is_pwd=payload.profile.is_pwd,
        gender=payload.profile.gender,
    )

    # Full rule-ranked list (not top-5) so eligible-first rerank sees all.
    # Read seam: verified facts override stored directory fields before scoring.
    all_scholarships = db.query(models.Scholarship).all()
    resolved = resolve_many(db, all_scholarships, subject_type="scholarship")
    rule_matches = get_recommendations(profile, [rv.view for rv in resolved])
    by_id = {m.scholarship_id: m for m in rule_matches}

    # Semantic boost (best-effort; None -> pure rule order).
    try:
        qvec = await asyncio.to_thread(emb.embed_query, payload.question)
    except Exception:  # noqa: BLE001
        qvec = None

    if qvec:
        scored: list[tuple[tuple, object]] = []
        for s in all_scholarships:
            m = by_id.get(s.id)
            if not m:
                continue
            vec = getattr(s, "embedding", None)
            sem = emb.cosine_similarity(qvec, vec) if vec and len(vec) == settings.embed_dim else 0.0
            combined = m.match_score + sem * 10.0
            # Eligible first, then combined score. Ineligible SC-only / PWD-only
            # schemes can never outrank an eligible one via semantics.
            scored.append(((0 if m.eligible else 1, -combined), m))
        scored.sort(key=lambda t: t[0])
        matches = [m for _, m in scored[:5]]
    else:
        matches = rule_matches[:5]

    # College retrieval for college-flavoured questions (top-3, semantic).
    top_colleges: list = []
    try:
        colleges = resolve_many(
            db, db.query(models.College).limit(200).all(), subject_type="college"
        )
        if qvec:
            cscored = []
            for rv in colleges:
                vec = getattr(rv.view, "embedding", None)
                if not vec or len(vec) != settings.embed_dim:
                    continue
                cscored.append((emb.cosine_similarity(qvec, vec), rv.view))
            cscored.sort(key=lambda t: t[0], reverse=True)
            top_colleges = [c for _, c in cscored[:3]]
        else:
            top_colleges = [rv.view for rv in colleges if rv.view.state == profile.state][:3]
    except Exception:  # noqa: BLE001
        top_colleges = []

    result = await generate_guidance(profile, payload.question, matches, top_colleges)

    return GuidanceResponse(
        response=result["response"],
        ai_powered=result["ai_powered"],
        provider=result["provider"],
        top_matches_used=len(matches),
    )
