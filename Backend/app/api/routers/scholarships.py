from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_admin_user
from app.db import models, schemas

router = APIRouter(prefix="/scholarships", tags=["scholarships"])


def _refresh_scholarship_embedding(scholarship_id: int, session_factory=None) -> None:
    """Background: (re-)embed one row. Never raises — logs only."""
    try:
        from app.services import embeddings as emb

        if session_factory is None:
            from app.db.database import SessionLocal

            session_factory = SessionLocal

        db = session_factory()
        try:
            s = db.get(models.Scholarship, scholarship_id)
            if not s:
                return
            text = emb.build_scholarship_text(s)
            if not text.strip():
                return
            vecs = emb.embed_documents([text])
            if vecs:
                s.embedding = vecs[0]
                s.embedding_updated_at = datetime.now(timezone.utc)
                db.commit()
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception(
            "background embedding refresh failed for scholarship %s", scholarship_id
        )


@router.get("", response_model=schemas.PaginatedScholarships)
def get_scholarships(
    search_query: Optional[str] = None,
    state: Optional[str] = None,
    category: Optional[str] = None,
    education_level: Optional[str] = None,
    max_income: Optional[int] = None,
    min_marks: Optional[float] = None,
    pwd_only: Optional[bool] = None,
    active_only: bool = True,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    query = db.query(models.Scholarship)

    if active_only:
        query = query.filter(models.Scholarship.is_active.is_(True))

    if search_query:
        search_pattern = f"%{search_query}%"
        query = query.filter(
            (models.Scholarship.title.ilike(search_pattern))
            | (models.Scholarship.description.ilike(search_pattern))
        )

    if state:
        query = query.filter(
            (models.Scholarship.state == state)
            | (models.Scholarship.state == "All India")
        )
    if category:
        query = query.filter(
            (models.Scholarship.category == category)
            | (models.Scholarship.category == "All")
        )
    if education_level:
        query = query.filter(models.Scholarship.education_level == education_level)
    if max_income is not None:
        query = query.filter(
            (models.Scholarship.max_family_income >= max_income)
            | (models.Scholarship.max_family_income.is_(None))
        )
    if min_marks is not None:
        query = query.filter(models.Scholarship.min_marks_percent <= min_marks)
    if pwd_only is not None:
        if not pwd_only:
            query = query.filter(models.Scholarship.pwd_only.is_(False))

    total_count = query.count()
    data = query.offset(skip).limit(limit).all()
    
    return {"count": total_count, "data": data}


@router.get("/semantic", response_model=schemas.PaginatedSemanticScholarships)
def semantic_search_scholarships(
    q: str = Query(..., min_length=2, description="Natural-language query"),
    state: Optional[str] = None,
    category: Optional[str] = None,
    education_level: Optional[str] = None,
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Hard SQL filters first, then cosine ranking. Falls back to ILIKE."""
    from app.core.config import settings
    from app.services import embeddings as emb

    query = db.query(models.Scholarship).filter(models.Scholarship.is_active.is_(True))
    if state:
        query = query.filter(
            (models.Scholarship.state == state)
            | (models.Scholarship.state == "All India")
        )
    if category:
        query = query.filter(
            (models.Scholarship.category == category)
            | (models.Scholarship.category == "All")
        )
    if education_level:
        query = query.filter(models.Scholarship.education_level == education_level)
    candidates = query.limit(200).all()

    qvec = emb.embed_query(q)
    scored: list[tuple[float, models.Scholarship]] = []
    if qvec:
        for c in candidates:
            vec = getattr(c, "embedding", None)
            if not vec or len(vec) != settings.embed_dim:
                continue
            scored.append((emb.cosine_similarity(qvec, vec), c))
        scored.sort(key=lambda t: t[0], reverse=True)
    if not scored:
        # Keyword fallback (no error — embeddings are best-effort).
        # Same hard filters + ILIKE on title/description. Reached when the
        # query won't embed AND on cold start (query embedded, rows not yet).
        pattern = f"%{q}%"
        fbq = db.query(models.Scholarship).filter(models.Scholarship.is_active.is_(True))
        if state:
            fbq = fbq.filter(
                (models.Scholarship.state == state)
                | (models.Scholarship.state == "All India")
            )
        if category:
            fbq = fbq.filter(
                (models.Scholarship.category == category)
                | (models.Scholarship.category == "All")
            )
        if education_level:
            fbq = fbq.filter(models.Scholarship.education_level == education_level)
        fb = (
            fbq.filter(
                (models.Scholarship.title.ilike(pattern))
                | (models.Scholarship.description.ilike(pattern))
            )
            .limit(limit)
            .all()
        )
        return {
            "count": len(fb),
            "query": q,
            "provider": "keyword-fallback",
            "data": [{**schemas.ScholarshipResponse.model_validate(c).model_dump(), "semantic_score": 0.0} for c in fb],
        }

    top = scored[:limit]
    return {
        "count": len(top),
        "query": q,
        "provider": settings.embed_model,
        "data": [
            {**schemas.ScholarshipResponse.model_validate(s).model_dump(), "semantic_score": round(score, 4)}
            for score, s in top
        ],
    }


@router.get("/{scholarship_id}", response_model=schemas.ScholarshipResponse)
def get_scholarship_by_id(scholarship_id: int, db: Session = Depends(get_db)):
    scholarship = (
        db.query(models.Scholarship)
        .filter(models.Scholarship.id == scholarship_id)
        .first()
    )
    if not scholarship:
        raise HTTPException(status_code=404, detail="Scholarship not found")
    return scholarship


@router.post("", response_model=schemas.ScholarshipResponse, status_code=201)
def create_scholarship(
    scholarship_in: schemas.ScholarshipCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    current_admin: models.User = Depends(get_current_admin_user),
):
    if scholarship_in.college_id is not None:
        college = db.get(models.College, scholarship_in.college_id)
        if college is None:
            raise HTTPException(status_code=404, detail="College not found")

    new_scholarship = models.Scholarship(**scholarship_in.model_dump())
    db.add(new_scholarship)
    db.commit()
    db.refresh(new_scholarship)
    background.add_task(_refresh_scholarship_embedding, new_scholarship.id)
    return new_scholarship


@router.patch("/{scholarship_id}", response_model=schemas.ScholarshipResponse)
def update_scholarship(
    scholarship_id: int,
    scholarship_in: schemas.ScholarshipUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    current_admin: models.User = Depends(get_current_admin_user),
):
    scholarship = (
        db.query(models.Scholarship)
        .filter(models.Scholarship.id == scholarship_id)
        .first()
    )
    if not scholarship:
        raise HTTPException(status_code=404, detail="Scholarship not found")

    if scholarship_in.college_id is not None:
        college = db.get(models.College, scholarship_in.college_id)
        if college is None:
            raise HTTPException(status_code=404, detail="College not found")

    update_data = scholarship_in.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(scholarship, key, value)

    db.commit()
    db.refresh(scholarship)
    # Text fields changed -> stale vector; refresh in background.
    if any(k in update_data for k in ("title", "provider", "description", "education_level", "state", "category")):
        background.add_task(_refresh_scholarship_embedding, scholarship.id)
    return scholarship
