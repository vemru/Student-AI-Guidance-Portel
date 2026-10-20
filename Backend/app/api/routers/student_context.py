"""Student profile and preferences API.

Both resources are one-per-user and fully editable:

- ``GET`` returns 404 until the student has saved the resource. There is no
  implicit empty profile: "not created" and "every field unstated" mean the
  same thing to eligibility, and 404 says so more honestly.
- ``PUT`` is a full replace. Omitted or null fields become "not stated", never
  a default that could fake an eligibility decision.
- Preferences are ranking-only and never change a hard eligibility finding
  (planning-files/PRD.md, product principles).
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.db import models, schemas

router = APIRouter(prefix="/students", tags=["students"])


def _owned(db: Session, model, user_id: int):
    return db.query(model).filter(model.user_id == user_id).first()


def _apply(record, payload: BaseModel):
    for field, value in payload.model_dump().items():
        setattr(record, field, value)


def _upsert(db: Session, model, user_id: int, payload: BaseModel):
    record = _owned(db, model, user_id)
    if record is None:
        record = model(user_id=user_id)
        db.add(record)
    _apply(record, payload)
    try:
        db.commit()
    except IntegrityError:
        # Concurrent first save: another request inserted the row after our
        # read, and the unique user_id index rejected ours. Adopt the winning
        # row and apply the same values instead of returning 500.
        db.rollback()
        record = _owned(db, model, user_id)
        if record is None:
            raise
        _apply(record, payload)
        db.commit()
    db.refresh(record)
    return record


def _require(db: Session, model, user_id: int, detail: str):
    record = _owned(db, model, user_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return record


@router.get("/me/profile", response_model=schemas.StudentProfileRead)
def read_profile(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The student's saved profile, or 404 before the first save."""
    return _require(db, models.StudentProfile, current_user.id, "No student profile saved yet")


@router.put("/me/profile", response_model=schemas.StudentProfileRead)
def upsert_profile(
    payload: schemas.StudentProfileUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Create or fully replace the student's profile."""
    return _upsert(db, models.StudentProfile, current_user.id, payload)


@router.get("/me/preferences", response_model=schemas.StudentPreferencesRead)
def read_preferences(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The student's saved preferences, or 404 before the first save."""
    return _require(db, models.StudentPreferences, current_user.id, "No preferences saved yet")


@router.put("/me/preferences", response_model=schemas.StudentPreferencesRead)
def upsert_preferences(
    payload: schemas.StudentPreferencesUpsert,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Create or fully replace the student's preferences."""
    return _upsert(db, models.StudentPreferences, current_user.id, payload)
