from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_admin_user
from app.db import models, schemas

router = APIRouter(prefix="/colleges", tags=["colleges"])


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


@router.get("/{college_id}", response_model=schemas.CollegeResponse)
def get_college_by_id(college_id: int, db: Session = Depends(get_db)):
    college = db.query(models.College).filter(models.College.id == college_id).first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found")
    return college


@router.post("", response_model=schemas.CollegeResponse, status_code=201)
def create_college(
    college_in: schemas.CollegeCreate,
    db: Session = Depends(get_db),
    current_admin: models.User = Depends(get_current_admin_user),
):
    new_college = models.College(**college_in.model_dump())
    db.add(new_college)
    db.commit()
    db.refresh(new_college)
    return new_college


@router.put("/{college_id}", response_model=schemas.CollegeResponse)
def update_college(
    college_id: int,
    college_in: schemas.CollegeCreate,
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
