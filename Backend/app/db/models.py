from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Table, Text, func
from sqlalchemy.orm import relationship

from app.db.database import Base


class Scholarship(Base):
    __tablename__ = "scholarships"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    provider = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)

    # Eligibility filter fields
    state = Column(String(100), default="All India")
    education_level = Column(String(100), nullable=False)
    min_marks_percent = Column(Float, default=0.0)
    max_family_income = Column(Integer, nullable=True)
    category = Column(String(100), default="All")
    pwd_only = Column(Boolean, default=False)

    # Award details
    amount = Column(String(100), nullable=True)
    deadline = Column(String(50), nullable=True)
    apply_link = Column(String(500), nullable=True)
    is_active = Column(Boolean, default=True)
    college_id = Column(Integer, ForeignKey("colleges.id"), nullable=True, index=True)

    college = relationship("College", back_populates="scholarships")


class College(Base):
    __tablename__ = "colleges"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    state = Column(String(100), nullable=False)
    city = Column(String(100), nullable=False)
    courses_offered = Column(String(255), nullable=True)
    is_recognized = Column(Boolean, default=True)
    website = Column(String(255), nullable=True)

    scholarships = relationship("Scholarship", back_populates="college")


# Association table: user saved scholarships
user_scholarships = Table(
    "user_scholarships",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("scholarship_id", Integer, ForeignKey("scholarships.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    saved_scholarships = relationship("Scholarship", secondary=user_scholarships, backref="saved_by_users")

