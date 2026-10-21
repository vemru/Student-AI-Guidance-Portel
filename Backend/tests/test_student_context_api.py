"""Editable student profile and preferences (planning-files/DATA_MODEL.md).

HTTP-only, like the existing flow specs: assert on responses, never internals.
`None`/omitted means "not stated" — never a permissive default.
"""

from app.core import security
from app.db import models

PROFILE_URL = "/api/v1/students/me/profile"
PREFERENCES_URL = "/api/v1/students/me/preferences"
PASSWORD = "securepass123"


def _headers(client, db_session, email="context-student@example.com"):
    db_session.add(
        models.User(
            email=email,
            hashed_password=security.hash_password(PASSWORD),
            full_name="Context Student",
        )
    )
    db_session.commit()
    login = client.post("/api/v1/auth/login", data={"username": email, "password": PASSWORD})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_student_context_requires_authentication(client):
    assert client.get(PROFILE_URL).status_code == 401
    assert client.put(PROFILE_URL, json={}).status_code == 401
    assert client.get(PREFERENCES_URL).status_code == 401
    assert client.put(PREFERENCES_URL, json={}).status_code == 401


def test_profile_is_404_until_first_save(client, db_session):
    headers = _headers(client, db_session)

    assert client.get(PROFILE_URL, headers=headers).status_code == 404


def test_profile_round_trip(client, db_session):
    headers = _headers(client, db_session)

    saved = client.put(
        PROFILE_URL,
        headers=headers,
        json={
            "education_level": "Diploma",
            "current_branch": "Computer Engineering",
            "marks_percent": 72.5,
            "family_income": 400000,
            "domicile_state": "Gujarat",
            "category": "OBC",
            "gender": "female",
            "is_pwd": False,
            "entrance_exam_status": [{"exam": "GUJCET", "status": "appeared"}],
            "documents_available": ["income_certificate", "marksheet"],
        },
    )

    assert saved.status_code == 200
    body = saved.json()
    assert body["domicile_state"] == "Gujarat"
    assert body["gender"] == "female"
    assert body["entrance_exam_status"] == [{"exam": "GUJCET", "status": "appeared"}]
    assert body["documents_available"] == ["income_certificate", "marksheet"]
    assert body["updated_at"] is not None

    fetched = client.get(PROFILE_URL, headers=headers)
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_profile_put_replaces_previous_values(client, db_session):
    """One editable profile per user: PUT replaces, omitted fields clear."""
    headers = _headers(client, db_session)
    client.put(
        PROFILE_URL,
        headers=headers,
        json={"education_level": "Diploma", "marks_percent": 72.5, "family_income": 400000},
    )

    replaced = client.put(PROFILE_URL, headers=headers, json={"domicile_state": "Gujarat"})

    body = replaced.json()
    assert body["domicile_state"] == "Gujarat"
    assert body["education_level"] is None
    assert body["marks_percent"] is None
    assert body["family_income"] is None
    assert body["is_pwd"] is None
    assert body["documents_available"] is None


def test_unstated_pwd_and_marks_stay_null_not_false(client, db_session):
    """`None` must survive as 'not stated'; a False/0 default would fake a decision."""
    headers = _headers(client, db_session)

    body = client.put(PROFILE_URL, headers=headers, json={}).json()

    assert body["is_pwd"] is None
    assert body["marks_percent"] is None
    assert body["family_income"] is None
    assert body["domicile_state"] is None
    assert body["gender"] is None


def test_profiles_do_not_leak_between_users(client, db_session):
    first = _headers(client, db_session, "first@example.com")
    second = _headers(client, db_session, "second@example.com")

    client.put(PROFILE_URL, headers=first, json={"domicile_state": "Gujarat"})
    assert client.get(PROFILE_URL, headers=second).status_code == 404

    client.put(PROFILE_URL, headers=second, json={"domicile_state": "Kerala"})
    assert client.get(PROFILE_URL, headers=first).json()["domicile_state"] == "Gujarat"
    assert client.get(PROFILE_URL, headers=second).json()["domicile_state"] == "Kerala"


def test_unknown_document_exam_status_and_marks_are_rejected(client, db_session):
    headers = _headers(client, db_session)

    assert (
        client.put(PROFILE_URL, headers=headers, json={"documents_available": ["selfie"]}).status_code
        == 422
    )
    assert (
        client.put(
            PROFILE_URL,
            headers=headers,
            json={"entrance_exam_status": [{"exam": "GUJCET", "status": "maybe"}]},
        ).status_code
        == 422
    )
    assert (
        client.put(PROFILE_URL, headers=headers, json={"marks_percent": 120}).status_code == 422
    )
    assert (
        client.put(PROFILE_URL, headers=headers, json={"gender": "unknown"}).status_code == 422
    )


def test_preferences_round_trip_and_validation(client, db_session):
    headers = _headers(client, db_session)

    assert client.get(PREFERENCES_URL, headers=headers).status_code == 404

    saved = client.put(
        PREFERENCES_URL,
        headers=headers,
        json={
            "budget_limit": 100000,
            "preferred_states": ["Gujarat", "Maharashtra"],
            "preferred_branches": ["Computer Engineering"],
            "career_goal": "Software engineer",
            "hostel_required": True,
            "college_types": ["government"],
            "risk_sensitivity": "medium",
        },
    )
    assert saved.status_code == 200
    assert client.get(PREFERENCES_URL, headers=headers).json() == saved.json()

    rejected = client.put(
        PREFERENCES_URL,
        headers=headers,
        json={"college_types": ["ivy"], "risk_sensitivity": "extreme"},
    )
    assert rejected.status_code == 422
    assert "college_types" in rejected.text
    assert "risk_sensitivity" in rejected.text


def test_unknown_payload_keys_are_rejected_not_silently_wiped(client, db_session):
    """`extra="forbid"`: a misspelled field must 422, not clear the field the
    student actually meant. PUT is a full replace, so a silently ignored key
    wipes real data on the next request."""
    headers = _headers(client, db_session)
    client.put(
        PROFILE_URL,
        headers=headers,
        json={"domicile_state": "Gujarat", "education_level": "Diploma"},
    )

    typo = client.put(
        PROFILE_URL,
        headers=headers,
        json={"domicile_state": "Gujarat", "education_leval": "Diploma"},
    )

    assert typo.status_code == 422
    assert client.get(PROFILE_URL, headers=headers).json()["education_level"] == "Diploma"

    preferences = client.put(
        PREFERENCES_URL,
        headers=headers,
        json={"risk_sensitivity": "low", "risk_profile": "low"},
    )
    assert preferences.status_code == 422
    assert client.get(PREFERENCES_URL, headers=headers).status_code == 404


def test_concurrent_first_save_adopts_the_winning_row(client, db_session, monkeypatch):
    """The unique user_id index can reject the loser of a first-save race.
    The endpoint must apply the request to the winning row, not return 500."""
    from app.api.routers import student_context as student_context_router

    headers = _headers(client, db_session, email="race-student@example.com")
    user = (
        db_session.query(models.User)
        .filter(models.User.email == "race-student@example.com")
        .one()
    )
    db_session.add(models.StudentProfile(user_id=user.id, domicile_state="Rajasthan"))
    db_session.commit()

    real_owned = student_context_router._owned
    calls = {"count": 0}

    def racy_owned(db, model, user_id):
        calls["count"] += 1
        if calls["count"] == 1:
            # The read happened before the concurrent insert became visible.
            return None
        return real_owned(db, model, user_id)

    monkeypatch.setattr(student_context_router, "_owned", racy_owned)

    response = client.put(PROFILE_URL, headers=headers, json={"domicile_state": "Gujarat"})

    assert response.status_code == 200
    assert response.json()["domicile_state"] == "Gujarat"
    assert client.get(PROFILE_URL, headers=headers).json()["domicile_state"] == "Gujarat"
