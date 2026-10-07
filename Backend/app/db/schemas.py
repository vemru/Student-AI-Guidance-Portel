from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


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
