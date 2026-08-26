from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_admin_user
from app.db import models, schemas

router = APIRouter(prefix="/scholarships", tags=["scholarships"])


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
    return new_scholarship


@router.put("/{scholarship_id}", response_model=schemas.ScholarshipResponse)
def update_scholarship(
    scholarship_id: int,
    scholarship_in: schemas.ScholarshipCreate,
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
    return scholarship
