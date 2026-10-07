from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.db import models, schemas

router = APIRouter(prefix="/users", tags=["users"])

@router.post("/me/bookmarks/{scholarship_id}", response_model=schemas.ScholarshipResponse)
def bookmark_scholarship(
    scholarship_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    scholarship = db.query(models.Scholarship).filter(models.Scholarship.id == scholarship_id).first()
    if not scholarship:
        raise HTTPException(status_code=404, detail="Scholarship not found")
    
    if scholarship in current_user.saved_scholarships:
        raise HTTPException(status_code=400, detail="Scholarship already bookmarked")
    
    current_user.saved_scholarships.append(scholarship)
    db.commit()
    db.refresh(scholarship)
    return scholarship


@router.get("/me/bookmarks", response_model=schemas.PaginatedScholarships)
def get_bookmarked_scholarships(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    bookmarks = current_user.saved_scholarships
    return {"count": len(bookmarks), "data": bookmarks[skip:skip + limit]}
