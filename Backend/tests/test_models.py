from app.core import security
from app.db import models


def test_scholarship_defaults(db_session):
    scholarship = models.Scholarship(title="Test Scheme", education_level="Diploma")
    db_session.add(scholarship)
    db_session.commit()

    assert scholarship.id is not None
    assert scholarship.is_active is True
    assert scholarship.state == "All India"
    assert scholarship.category == "All"
    assert scholarship.pwd_only is False


def test_college_requires_name_state_city(db_session):
    college = models.College(
        name="SVNIT",
        state="Gujarat",
        city="Surat",
        courses_offered="B.Tech",
        is_recognized=True,
        website="https://www.svnit.ac.in",
    )
    db_session.add(college)
    db_session.commit()

    assert college.id is not None
    assert college.is_recognized is True


def test_user_creation_and_query(db_session):
    db_session.add(
        models.User(
            email="student@example.com",
            hashed_password=security.hash_password("securepass123"),
            full_name="Test Student",
        )
    )
    db_session.commit()

    user = (
        db_session.query(models.User)
        .filter(models.User.email == "student@example.com")
        .first()
    )
    assert user is not None
    assert user.full_name == "Test Student"
    assert user.is_active is True
    assert user.is_superuser is False
    assert user.hashed_password != "securepass123"
    assert security.verify_password("securepass123", user.hashed_password)
