from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_admin_user
from app.db import models, schemas

router = APIRouter(prefix="/colleges", tags=["colleges"])


def _refresh_college_embedding(college_id: int, session_factory=None) -> None:
    try:
        from app.services import embeddings as emb

        if session_factory is None:
            from app.db.database import SessionLocal

            session_factory = SessionLocal

        db = session_factory()
        try:
            c = db.get(models.College, college_id)
            if not c:
                return
            text = emb.build_college_text(c)
            if not text.strip():
                return
            vecs = emb.embed_documents([text])
            if vecs:
                c.embedding = vecs[0]
                c.embedding_updated_at = datetime.now(timezone.utc)
                db.commit()
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception(
            "background embedding refresh failed for college %s", college_id
        )


@router.get("", response_model=schemas.CollegeListResponse)
def get_colleges(
    state: Optional[str] = None,
    city: Optional[str] = None,
    recognized_only: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    query = db.query(models.College)

    if state:
        query = query.filter(models.College.state == state)
    if city:
        query = query.filter(models.College.city == city)
    if recognized_only is not None:
        query = query.filter(models.College.is_recognized == recognized_only)

    data = query.all()
    return {"count": len(data), "data": data}


@router.get("/semantic", response_model=schemas.PaginatedSemanticColleges)
def semantic_search_colleges(
    q: str = Query(..., min_length=2, description="Natural-language query"),
    state: Optional[str] = None,
    city: Optional[str] = None,
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """First college text search: hard filters in SQL, cosine ranking."""
    from app.core.config import settings
    from app.services import embeddings as emb

    query = db.query(models.College)
    if state:
        query = query.filter(models.College.state == state)
    if city:
        query = query.filter(models.College.city == city)
    candidates = query.limit(200).all()

    qvec = emb.embed_query(q)
    scored: list[tuple[float, models.College]] = []
    if qvec:
        for c in candidates:
            vec = getattr(c, "embedding", None)
            if not vec or len(vec) != settings.embed_dim:
                continue
            scored.append((emb.cosine_similarity(qvec, vec), c))
        scored.sort(key=lambda t: t[0], reverse=True)
    if not scored:
        # Keyword fallback — also covers cold start (query embedded, rows not yet).
        pattern = f"%{q}%"
        fb = [c for c in candidates if pattern.strip("%").lower() in (c.name or "").lower()]
        if not fb:
            fb = [c for c in candidates if pattern.strip("%").lower() in ((c.courses_offered or "") + (c.eligibility_notes or "")).lower()]
        fb = fb[:limit]
        return {
            "count": len(fb),
            "query": q,
            "provider": "keyword-fallback",
            "data": [{**schemas.CollegeResponse.model_validate(c).model_dump(), "semantic_score": 0.0} for c in fb],
        }

    top = scored[:limit]
    return {
        "count": len(top),
        "query": q,
        "provider": settings.embed_model,
        "data": [
            {**schemas.CollegeResponse.model_validate(c).model_dump(), "semantic_score": round(s, 4)}
            for s, c in top
        ],
    }


@router.get("/{college_id}", response_model=schemas.CollegeResponse)
def get_college_by_id(college_id: int, db: Session = Depends(get_db)):
    college = db.query(models.College).filter(models.College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found")
    return college


@router.post("", response_model=schemas.CollegeResponse, status_code=201)
def create_college(
    college_in: schemas.CollegeCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    current_admin: models.User = Depends(get_current_admin_user),
):
    new_college = models.College(**college_in.model_dump())
    db.add(new_college)
    db.commit()
    db.refresh(new_college)
    background.add_task(_refresh_college_embedding, new_college.id)
    return new_college


@router.patch("/{college_id}", response_model=schemas.CollegeResponse)
def update_college(
    college_id: int,
    college_in: schemas.CollegeUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    current_admin: models.User = Depends(get_current_admin_user),
):
    college = db.query(models.College).filter(models.College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found")

    update_data = college_in.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(college, key, value)

    db.commit()
    db.refresh(college)
    if any(k in update_data for k in ("name", "courses_offered", "city", "state", "eligibility_notes", "entrance_exams")):
        background.add_task(_refresh_college_embedding, college.id)
    return college


@router.get("/{college_id}/scholarships", response_model=schemas.PaginatedScholarships)
def get_scholarships_for_college(college_id: int, db: Session = Depends(get_db)):
    # Verify college exists
    college = db.query(models.College).filter(models.College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found")

    # Fetch associated scholarships
    scholarships = (
        db.query(models.Scholarship)
        .filter(models.Scholarship.college_id == college_id)
        .all()
    )
    return {"count": len(scholarships), "data": scholarships}
