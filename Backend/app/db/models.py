from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import relationship
from app.db.database import Base


class Scholarship(Base):
    __tablename__ = "scholarships"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    provider = Column(String(255), nullable=True)       # e.g., NSP, Govt of Gujarat, Corporate CSR
    description = Column(Text, nullable=True)

    # Eligibility Criteria (Filter Fields)
    state = Column(String(100), default="All India")    # Domicile state requirement
    education_level = Column(String(100), nullable=False)  # e.g., Diploma, UG, PG, Class 11-12
    min_marks_percent = Column(Float, default=0.0)      # Minimum academic % required
    max_family_income = Column(Integer, nullable=True)  # Annual family income limit in INR
    category = Column(String(100), default="All")       # SC, ST, OBC, General, EWS, Minority, All
    pwd_only = Column(Boolean, default=False)           # Disability requirement flag
    gender_eligibility = Column(String(20), nullable=True)  # None = open to all

    # Actionable Details
    amount = Column(String(100), nullable=True)         # e.g., "₹50,000 / year" or "Full Tuition"
    deadline = Column(String(50), nullable=True)        # Closing date
    apply_link = Column(String(500), nullable=True)     # Official portal URL
    is_active = Column(Boolean, default=True)           # Quick toggle flag
    college_id = Column(Integer, ForeignKey("colleges.id"), nullable=True, index=True)
    # Semantic search (Nemotron Embed via OpenRouter). JSON keeps SQLite +
    # Postgres working without pgvector; ~21KB/row at 1024 dims.
    embedding = Column(JSON, nullable=True)
    embedding_updated_at = Column(DateTime(timezone=True), nullable=True)

    college = relationship("College", back_populates="scholarships")


class College(Base):
    __tablename__ = "colleges"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    state = Column(String(100), nullable=False)
    city = Column(String(100), nullable=False)
    courses_offered = Column(String(255), nullable=True)  # e.g., Diploma, BE/B.Tech, B.Sc
    is_recognized = Column(Boolean, default=True)         # UGC / AICTE recognition flag
    website = Column(String(255), nullable=True)
    entrance_exams = Column(String(255), nullable=True)   # e.g., JEE Main via JoSAA, GUJCET via ACPC
    lateral_entry = Column(Boolean, default=False)        # Diploma-to-degree lateral entry supported
    eligibility_notes = Column(Text, nullable=True)       # Admission eligibility details
    admission_url = Column(String(500), nullable=True)    # Counselling / admission portal URL
    embedding = Column(JSON, nullable=True)
    embedding_updated_at = Column(DateTime(timezone=True), nullable=True)

    scholarships = relationship("Scholarship", back_populates="college")


user_scholarships = Table(
    "user_scholarships",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("scholarship_id", Integer, ForeignKey("scholarships.id"), primary_key=True)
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

    student_profile = relationship(
        "StudentProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        single_parent=True,
    )
    student_preferences = relationship(
        "StudentPreferences",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        single_parent=True,
    )


class StudentProfile(Base):
    """Editable student-side profile (DATA_MODEL.md: student_profiles).

    One row per user; sensitive fields are optional and used only for
    eligibility calculations that need them. ``None`` means "not stated":
    eligibility must treat it as unknown, never as a permissive default.
    """

    __tablename__ = "student_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    education_level = Column(String(100), nullable=True)
    current_branch = Column(String(150), nullable=True)
    marks_percent = Column(Float, nullable=True)
    family_income = Column(Integer, nullable=True)
    domicile_state = Column(String(100), nullable=True)
    category = Column(String(100), nullable=True)
    gender = Column(String(20), nullable=True)       # None = not stated
    is_pwd = Column(Boolean, nullable=True)          # None = not stated, not "no"
    entrance_exam_status = Column(JSON, nullable=True)   # [{"exam": str, "status": str}]
    documents_available = Column(JSON, nullable=True)    # [document kind]
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="student_profile")


class StudentPreferences(Base):
    """Ranking preferences (DATA_MODEL.md: student_preferences).

    Preferences reorder viable options; they never alter a hard eligibility
    finding.
    """

    __tablename__ = "student_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    budget_limit = Column(Integer, nullable=True)
    preferred_states = Column(JSON, nullable=True)
    preferred_branches = Column(JSON, nullable=True)
    career_goal = Column(String(255), nullable=True)
    hostel_required = Column(Boolean, nullable=True)
    college_types = Column(JSON, nullable=True)
    risk_sensitivity = Column(String(20), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="student_preferences")


class EvidenceSource(Base):
    """One discovered source (DATA_MODEL.md: evidence_sources).

    Identity is ``(url, content_fingerprint)``: re-fetching the same URL with
    unchanged content reuses the row, while a changed page creates a new row
    instead of silently rewriting what a recorded fact was based on.
    ``authority_scope`` is a list of ``"<subject_type>.<fact_key>"`` entries
    (or ``"<subject_type>.*"`` / ``"*"``) this source may establish.
    """

    __tablename__ = "evidence_sources"

    id = Column(Integer, primary_key=True, index=True)
    url = Column(String(500), nullable=False)
    canonical_url = Column(String(500), nullable=True)
    publisher = Column(String(255), nullable=True)
    domain = Column(String(255), nullable=False)
    source_class = Column(String(50), nullable=False)   # official / reputable_secondary / community / platform
    published_at = Column(DateTime(timezone=True), nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=False)
    authority_scope = Column(JSON, nullable=False)
    content_fingerprint = Column(String(64), nullable=False)  # sha256 hex
    terms_status = Column(String(50), nullable=False)         # permitted / denied / unknown

    __table_args__ = (
        UniqueConstraint("url", "content_fingerprint", name="uq_evidence_source_url_fingerprint"),
        CheckConstraint(
            "source_class IN ('official','reputable_secondary','community','platform')",
            name="ck_evidence_source_class",
        ),
        CheckConstraint(
            "terms_status IN ('permitted','denied','unknown')",
            name="ck_evidence_source_terms_status",
        ),
    )


class VerifiedFact(Base):
    """Versioned fact history (DATA_MODEL.md: verified_facts).

    A fact is never silently overwritten: recording a newer current fact for
    the same subject/key/year marks the previous one ``superseded``. ``value_json``
    is always stored as ``{"value": <X>}`` so an explicit ``None`` survives
    JSON round-trips on both Postgres and SQLite. Only ``current`` rows inside
    their ``effective_to`` window are read back.
    """

    __tablename__ = "verified_facts"

    id = Column(Integer, primary_key=True, index=True)
    subject_type = Column(String(20), nullable=False)   # scholarship | college
    subject_id = Column(Integer, nullable=False)
    fact_key = Column(String(100), nullable=False)
    value_json = Column(JSON, nullable=False)
    evidence_source_id = Column(
        Integer, ForeignKey("evidence_sources.id"), nullable=False
    )
    effective_academic_year = Column(
        String(50), nullable=False, server_default="cycle_independent"
    )
    effective_from = Column(DateTime(timezone=True), nullable=True)
    effective_to = Column(DateTime(timezone=True), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verification_status = Column(String(20), nullable=False, default="current")
    supersedes_fact_id = Column(
        Integer, ForeignKey("verified_facts.id"), nullable=True
    )
    confidence = Column(Float, nullable=True)

    evidence_source = relationship("EvidenceSource")

    __table_args__ = (
        CheckConstraint(
            "subject_type IN ('scholarship','college','pathway')",
            name="ck_verified_fact_subject_type",
        ),
        CheckConstraint(
            "verification_status IN ('current','superseded','disputed','rejected')",
            name="ck_verified_fact_status",
        ),
        Index("verified_facts_evidence_source_id", "evidence_source_id"),
        Index("verified_facts_supersedes_fact_id", "supersedes_fact_id"),
        # At most one current fact per subject/key/academic-year on any backend.
        Index(
            "uq_current_verified_fact",
            "subject_type",
            "subject_id",
            "fact_key",
            "effective_academic_year",
            unique=True,
            postgresql_where=text("verification_status = 'current'"),
            sqlite_where=text("verification_status = 'current'"),
        ),
    )


class EducationPathway(Base):
    """Structured educational pathway / transition (DATA_MODEL.md: education_pathways).

    Represents an official admission transition, e.g. Diploma -> B.Tech lateral entry.
    Requirements are versioned and linked atomically to a verified fact.
    """

    __tablename__ = "education_pathways"

    id = Column(Integer, primary_key=True, index=True)
    from_level = Column(String(50), nullable=False)
    to_level = Column(String(50), nullable=False)
    branch_mapping = Column(JSON, nullable=False)
    authority = Column(String(100), nullable=False)
    state = Column(String(100), nullable=False)
    requirements_json = Column(JSON, nullable=False)
    effective_academic_year = Column(String(50), nullable=False)
    # DEPRECATED: pathway facts are resolved dynamically by fact_key via resolve_pathway_facts.
    # Left NULL on new writes; retained as nullable column for backwards compatibility.
    current_fact_id = Column(
        Integer, ForeignKey("verified_facts.id"), nullable=True, index=True
    )
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    current_fact = relationship("VerifiedFact", foreign_keys=[current_fact_id])

    __table_args__ = (
        UniqueConstraint(
            "from_level",
            "to_level",
            "authority",
            "state",
            "effective_academic_year",
            name="uq_education_pathway_cycle",
        ),
    )
