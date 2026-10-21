from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator


# --- SCHOLARSHIP SCHEMAS ---

class ScholarshipBase(BaseModel):
    title: str
    provider: Optional[str] = None
    description: Optional[str] = None
    state: str
    education_level: str
    min_marks_percent: float
    max_family_income: Optional[int] = None
    category: str
    pwd_only: bool
    # Tolerant on purpose: legacy/external rows may use aliases; the
    # eligibility engine normalizes them, and NULL means open to all.
    gender_eligibility: Optional[str] = Field(None, max_length=20, examples=["female"])
    amount: Optional[str] = None
    deadline: Optional[str] = None
    apply_link: Optional[str] = None
    is_active: bool
    college_id: Optional[int] = None


class ScholarshipCreate(ScholarshipBase):
    pass


class ScholarshipUpdate(BaseModel):
    title: Optional[str] = None
    provider: Optional[str] = None
    description: Optional[str] = None
    state: Optional[str] = None
    education_level: Optional[str] = None
    min_marks_percent: Optional[float] = None
    max_family_income: Optional[int] = None
    category: Optional[str] = None
    pwd_only: Optional[bool] = None
    gender_eligibility: Optional[str] = Field(None, max_length=20)
    amount: Optional[str] = None
    deadline: Optional[str] = None
    apply_link: Optional[str] = None
    is_active: Optional[bool] = None
    college_id: Optional[int] = None


class ScholarshipResponse(ScholarshipBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class PaginatedScholarships(BaseModel):
    count: int
    data: list[ScholarshipResponse]


class SemanticScholarshipHit(ScholarshipResponse):
    semantic_score: float = 0.0


class PaginatedSemanticScholarships(BaseModel):
    count: int
    query: str
    provider: str  # embed model or "keyword-fallback"
    data: list[SemanticScholarshipHit]


# --- COLLEGE SCHEMAS ---

class CollegeBase(BaseModel):
    name: str
    state: str
    city: str
    courses_offered: Optional[str] = None
    is_recognized: bool = True
    website: Optional[str] = None
    entrance_exams: Optional[str] = None
    lateral_entry: bool = False
    eligibility_notes: Optional[str] = None
    admission_url: Optional[str] = None


class CollegeCreate(CollegeBase):
    pass


class CollegeUpdate(BaseModel):
    name: Optional[str] = None
    state: Optional[str] = None
    city: Optional[str] = None
    courses_offered: Optional[str] = None
    is_recognized: Optional[bool] = None
    website: Optional[str] = None
    entrance_exams: Optional[str] = None
    lateral_entry: Optional[bool] = None
    eligibility_notes: Optional[str] = None
    admission_url: Optional[str] = None


class CollegeResponse(CollegeBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class CollegeListResponse(BaseModel):
    count: int
    data: list[CollegeResponse]


class SemanticCollegeHit(CollegeResponse):
    semantic_score: float = 0.0


class PaginatedSemanticColleges(BaseModel):
    count: int
    query: str
    provider: str
    data: list[SemanticCollegeHit]


# --- AUTH / USER SCHEMAS ---

class UserCreate(BaseModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8)
    full_name: Optional[str] = None

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, password: str) -> str:
        if len(password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        return password


class UserRead(BaseModel):
    id: int
    email: EmailStr
    full_name: Optional[str]
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    sub: Optional[str] = None


# --- STUDENT PROFILE / PREFERENCES SCHEMAS ---
#
# Structured vocabularies live here so both validation and documentation come
# from one place. Extending a vocabulary is a one-line change; free prose is
# deliberately not accepted (DATA_MODEL.md: "structured list/status, not free
# prose", "structured checklist").

ExamStatus = Literal["planned", "appeared", "passed", "not_appeared"]
DocumentKind = Literal[
    "income_certificate",
    "caste_certificate",
    "domicile_certificate",
    "marksheet",
    "bonafide_certificate",
    "disability_certificate",
    "aadhaar",
]
CollegeType = Literal["government", "private", "aided"]
RiskSensitivity = Literal["low", "medium", "high"]
Gender = Literal["female", "male", "other"]

ShortText = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class EntranceExamStatus(BaseModel):
    """Structured entrance-exam state: which exam, and how far the student got."""

    exam: ShortText = Field(examples=["GUJCET"])
    status: ExamStatus = Field(examples=["appeared"])


class StudentProfileUpsert(BaseModel):
    """Full profile payload. Every field is optional and `null`/omitted means
    "not stated" — eligibility treats it as unknown, never as a pass.

    `extra="forbid"`: PUT is a full replace, so an unknown key must 422 rather
    than be ignored while the field the student meant is cleared."""

    model_config = ConfigDict(extra="forbid")

    education_level: Optional[str] = Field(None, max_length=100, examples=["Diploma"])
    current_branch: Optional[str] = Field(None, max_length=150, examples=["Computer Engineering"])
    marks_percent: Optional[float] = Field(None, ge=0, le=100, examples=[72.5])
    family_income: Optional[int] = Field(None, ge=0, examples=[400000])
    domicile_state: Optional[str] = Field(None, max_length=100, examples=["Gujarat"])
    category: Optional[str] = Field(None, max_length=100, examples=["OBC"])
    gender: Optional[Gender] = Field(None, examples=["female"])
    is_pwd: Optional[bool] = None
    entrance_exam_status: Optional[list[EntranceExamStatus]] = None
    documents_available: Optional[list[DocumentKind]] = None


class StudentProfileRead(StudentProfileUpsert):
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class StudentPreferencesUpsert(BaseModel):
    """Ranking-only preferences; they never change an eligibility status.

    `extra="forbid"` for the same reason as the profile: a misspelled key must
    be rejected, not silently dropped from a full-replace payload."""

    model_config = ConfigDict(extra="forbid")

    budget_limit: Optional[int] = Field(None, ge=0, examples=[100000])
    preferred_states: Optional[list[ShortText]] = None
    preferred_branches: Optional[list[ShortText]] = None
    career_goal: Optional[str] = Field(None, max_length=255)
    hostel_required: Optional[bool] = None
    college_types: Optional[list[CollegeType]] = None
    risk_sensitivity: Optional[RiskSensitivity] = None


class StudentPreferencesRead(StudentPreferencesUpsert):
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
