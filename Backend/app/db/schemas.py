from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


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


class ScholarshipCreate(ScholarshipBase):
    pass


class ScholarshipResponse(ScholarshipBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class PaginatedScholarships(BaseModel):
    count: int
    data: list[ScholarshipResponse]


# --- COLLEGE SCHEMAS ---

class CollegeBase(BaseModel):
    name: str
    state: str
    city: str
    courses_offered: Optional[str] = None
    is_recognized: bool = True
    website: Optional[str] = None


class CollegeCreate(CollegeBase):
    pass


class CollegeResponse(CollegeBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class CollegeListResponse(BaseModel):
    count: int
    data: list[CollegeResponse]


# --- AUTH / USER SCHEMAS ---

class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: Optional[str] = None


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
