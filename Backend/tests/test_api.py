from app.db import models


def _add_sample_data(db):
    db.add_all(
        [
            models.Scholarship(
                title="SC Post Matric",
                provider="NSP",
                state="All India",
                education_level="Diploma",
                min_marks_percent=50.0,
                max_family_income=250000,
                category="SC",
                pwd_only=False,
                amount="Full Tuition",
                deadline="2026-10-31",
                apply_link="https://scholarships.gov.in",
                is_active=True,
            ),
            models.Scholarship(
                title="Gujarat OBC Scheme",
                provider="Govt of Gujarat",
                state="Gujarat",
                education_level="Diploma",
                min_marks_percent=50.0,
                max_family_income=600000,
                category="OBC",
                pwd_only=False,
                amount="15000 / year",
                deadline="2026-11-15",
                is_active=True,
            ),
            models.Scholarship(
                title="Archived Scheme",
                provider="Old Gov",
                state="All India",
                education_level="UG",
                category="All",
                is_active=False,
            ),
            models.College(
                name="SVNIT",
                state="Gujarat",
                city="Surat",
                courses_offered="B.Tech, M.Tech, PhD",
                is_recognized=True,
                website="https://www.svnit.ac.in",
            ),
            models.College(
                name="Some Private College",
                state="Gujarat",
                city="Ahmedabad",
                is_recognized=False,
            ),
        ]
    )
    db.commit()


def test_scholarships_empty_list(client):
    response = client.get("/api/v1/scholarships")
    assert response.status_code == 200
    assert response.json() == {"count": 0, "data": []}


def test_scholarship_filters(client, db_session):
    _add_sample_data(db_session)

    all_active = client.get("/api/v1/scholarships")
    assert all_active.status_code == 200
    assert all_active.json()["count"] == 2  # inactive one excluded by default

    by_state = client.get("/api/v1/scholarships", params={"state": "Gujarat"})
    assert by_state.json()["count"] == 2  # Gujarat-specific + All India schemes
    titles = {item["title"] for item in by_state.json()["data"]}
    assert titles == {"SC Post Matric", "Gujarat OBC Scheme"}

    by_category = client.get("/api/v1/scholarships", params={"category": "SC"})
    assert by_category.json()["count"] == 1

    by_education = client.get("/api/v1/scholarships", params={"education_level": "UG"})
    assert by_education.json()["count"] == 0  # inactive -> filtered out

    by_income = client.get("/api/v1/scholarships", params={"max_income": 300000})
    assert by_income.json()["count"] == 1

    include_inactive = client.get("/api/v1/scholarships", params={"active_only": "false"})
    assert include_inactive.json()["count"] == 3


def test_get_scholarship_by_id_not_found(client):
    response = client.get("/scholarships/999")
    assert response.status_code == 404


def test_college_filters(client, db_session):
    _add_sample_data(db_session)

    all_colleges = client.get("/api/v1/colleges")
    assert all_colleges.json()["count"] == 2

    by_city = client.get("/api/v1/colleges", params={"city": "Surat"})
    assert by_city.json()["count"] == 1
    assert by_city.json()["data"][0]["name"] == "SVNIT"

    recognized = client.get("/api/v1/colleges", params={"recognized_only": "true"})
    assert recognized.json()["count"] == 1


def test_register_login_me_flow(client):
    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "student@example.com",
            "password": "securepass123",
            "full_name": "Test Student",
        },
    )
    assert register.status_code == 201
    assert register.json()["email"] == "student@example.com"

    login = client.post(
        "/api/v1/auth/login",
        data={"username": "student@example.com", "password": "securepass123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "student@example.com"


def test_login_wrong_password(client):
    client.post(
        "/api/v1/auth/register",
        json={"email": "a@example.com", "password": "securepass123"},
    )
    response = client.post(
        "/api/v1/auth/login",
        data={"username": "a@example.com", "password": "wrongpass"},
    )
    assert response.status_code == 401


def test_me_rejects_invalid_token(client):
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-valid-token"}
    )
    assert response.status_code == 401
