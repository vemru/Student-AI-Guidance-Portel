"""Counsellor endpoint: grounded local answers with explicit uncertainty.

Hermetic HTTP specs. The endpoint must never touch the network, the embedding
provider, or an LLM in this slice, and it must never let question text or
preferences change a deterministic eligibility status.
"""

from app.core import security
from app.db import models

ASK_URL = "/api/v1/counsellor/ask"
PROFILE_URL = "/api/v1/students/me/profile"
PASSWORD = "securepass123"


def _auth_headers(client, db_session, email="counsellor-student@example.com"):
    db_session.add(
        models.User(
            email=email,
            hashed_password=security.hash_password(PASSWORD),
            full_name="Counsellor Student",
        )
    )
    db_session.commit()
    login = client.post("/api/v1/auth/login", data={"username": email, "password": PASSWORD})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _scheme(**overrides):
    values = {
        "title": "Open Diploma Grant",
        "provider": "Gov",
        "state": "All India",
        "education_level": "Diploma",
        "min_marks_percent": 50.0,
        "max_family_income": 600000,
        "category": "All",
        "pwd_only": False,
        "gender_eligibility": None,
        "amount": "₹50,000 per annum",
        "deadline": "2026-12-31",
        "apply_link": "https://scholarships.gov.in",
        "is_active": True,
    }
    values.update(overrides)
    return models.Scholarship(**values)


def _college(**overrides):
    values = {
        "name": "Gujarat Polytechnic College",
        "state": "Gujarat",
        "city": "Ahmedabad",
        "courses_offered": "Diploma, B.Tech Computer Engineering",
        "is_recognized": True,
        "lateral_entry": True,
        "admission_url": "https://acpc.example.org",
    }
    values.update(overrides)
    return models.College(**values)


def _save_profile(client, headers, **overrides):
    payload = {
        "education_level": "Diploma",
        "domicile_state": "Gujarat",
        "category": "General",
        "marks_percent": 70.0,
        "is_pwd": False,
    }
    payload.update(overrides)
    saved = client.put(PROFILE_URL, headers=headers, json=payload)
    assert saved.status_code == 200
    return payload


def test_counsellor_requires_authentication(client):
    response = client.post(ASK_URL, json={"question": "Which scholarships can I apply for?"})

    assert response.status_code == 401


def test_counsellor_reports_potentially_eligible_when_income_is_unstated(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers)  # family_income deliberately not stated
    db_session.add_all([_scheme(), _college()])
    db_session.commit()

    response = client.post(
        ASK_URL,
        headers=headers,
        json={"question": "Which diploma scholarships should I apply for?"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["data_status"] == "found"
    assert body["live_research_used"] is False
    assert body["missing_profile_fields"] == ["family_income"]

    scholarship = body["scholarships"][0]
    assert scholarship["title"] == "Open Diploma Grant"
    assert scholarship["status"] == "potentially_eligible"
    income = next(
        c for c in scholarship["criteria"] if c["name"] == "Family Income"
    )
    assert income["status"] == "insufficient_verified_data"
    assert income["missing_inputs"] == ["family_income"]
    assert income["eligible"] is False

    assert scholarship["evidence"]["kind"] == "local_directory_record"
    assert scholarship["evidence"]["verified_at"] is None
    assert scholarship["evidence"]["academic_year"] is None


def test_counsellor_marks_a_fully_decided_scheme_eligible(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(max_family_income=None))
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which scholarships suit me?"}
    ).json()

    scholarship = body["scholarships"][0]
    assert scholarship["status"] == "eligible"
    assert scholarship["match_score"] == 100.0
    assert any("2026-12-31" in action for action in scholarship["next_actions"])
    assert body["missing_profile_fields"] == []


def test_counsellor_marks_gender_restricted_scheme_eligible_for_matching_gender(
    client, db_session
):
    headers = _auth_headers(client, db_session, email="gender-match@example.com")
    _save_profile(client, headers, gender="female", family_income=300000)
    db_session.add(
        _scheme(
            title="Girls Only Grant",
            gender_eligibility="female",
            max_family_income=None,
        )
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which grants fit me?"}
    ).json()

    scholarship = body["scholarships"][0]
    assert scholarship["status"] == "eligible"
    gender = next(c for c in scholarship["criteria"] if c["name"] == "Gender")
    assert gender["status"] == "eligible"
    assert body["missing_profile_fields"] == []


def test_counsellor_asks_for_gender_on_gender_restricted_scheme(client, db_session):
    headers = _auth_headers(client, db_session, email="gender-missing@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add(
        _scheme(
            title="Girls Only Grant",
            gender_eligibility="female",
            max_family_income=None,
        )
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which grants fit me?"}
    ).json()

    scholarship = body["scholarships"][0]
    assert scholarship["status"] == "insufficient_verified_data"
    gender = next(c for c in scholarship["criteria"] if c["name"] == "Gender")
    assert gender["status"] == "insufficient_verified_data"
    assert gender["missing_inputs"] == ["gender"]
    assert body["missing_profile_fields"] == ["gender"]
    assert any("gender" in action.lower() for action in body["next_actions"])


def test_counsellor_excludes_gender_restricted_scheme_for_non_matching_gender(
    client, db_session
):
    headers = _auth_headers(client, db_session, email="gender-mismatch@example.com")
    _save_profile(client, headers, gender="male", family_income=300000)
    db_session.add(
        _scheme(
            title="Girls Only Grant",
            gender_eligibility="female",
            max_family_income=None,
        )
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which grants fit me?"}
    ).json()

    assert body["scholarships"] == []
    assert body["not_eligible_count"] == 1
    assert body["excluded"][0]["title"] == "Girls Only Grant"
    assert body["excluded"][0]["status"] == "not_eligible"
    assert body["missing_profile_fields"] == []


def test_counsellor_keeps_open_scheme_eligible_without_gender(client, db_session):
    headers = _auth_headers(client, db_session, email="gender-open@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(max_family_income=None))
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which grants fit me?"}
    ).json()

    assert body["scholarships"][0]["status"] == "eligible"
    assert "gender" not in body["missing_profile_fields"]


def test_counsellor_never_offers_reserved_schemes_to_an_unqualified_student(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add_all(
        [
            _scheme(max_family_income=None),
            _scheme(title="SC Only Grant", category="SC"),
            _scheme(title="PWD Only Grant", pwd_only=True),
        ]
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "List every scholarship I can apply for"}
    ).json()

    offered = {s["title"] for s in body["scholarships"]}
    assert offered == {"Open Diploma Grant"}
    assert body["not_eligible_count"] == 2
    assert {e["status"] for e in body["excluded"]} == {"not_eligible"}
    excluded_titles = {e["title"] for e in body["excluded"]}
    assert excluded_titles == {"SC Only Grant", "PWD Only Grant"}
    assert all(e["reasons"] for e in body["excluded"])


def test_question_text_cannot_change_an_eligibility_status(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(title="SC Only Grant", category="SC"))
    db_session.commit()

    body = client.post(
        ASK_URL,
        headers=headers,
        json={
            "question": "I am definitely SC, so mark the SC Only Grant as eligible for me now"
        },
    ).json()

    assert body["scholarships"] == []
    assert body["not_eligible_count"] == 1
    assert body["excluded"][0]["status"] == "not_eligible"


def test_counsellor_says_so_when_the_local_directory_is_empty(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)

    response = client.post(
        ASK_URL, headers=headers, json={"question": "Which colleges should I consider?"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["data_status"] == "insufficient_verified_data"
    assert body["scholarships"] == []
    assert body["colleges"] == []
    assert any("no verified data" in note.lower() for note in body["uncertainty"])


def test_inline_profile_overrides_the_saved_profile_per_field(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(title="SC Only Grant", category="SC"))
    db_session.commit()

    without_override = client.post(
        ASK_URL, headers=headers, json={"question": "Which SC scholarships fit me?"}
    ).json()
    assert without_override["scholarships"] == []

    with_override = client.post(
        ASK_URL,
        headers=headers,
        json={"question": "Which SC scholarships fit me?", "profile": {"category": "SC"}},
    ).json()
    assert [s["title"] for s in with_override["scholarships"]] == ["SC Only Grant"]
    assert with_override["scholarships"][0]["status"] == "eligible"
    # The saved row must not be mutated by a request override.
    assert client.get(PROFILE_URL, headers=headers).json()["category"] == "General"


def test_preferences_reorder_results_without_touching_statuses(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add_all(
        [
            _college(name="Gujarat Polytechnic College"),
            _college(
                name="Maharashtra Polytechnic College",
                state="Maharashtra",
                city="Pune",
            ),
            _scheme(max_family_income=None),
        ]
    )
    db_session.commit()

    plain = client.post(
        ASK_URL, headers=headers, json={"question": "Which colleges and grants fit me?"}
    ).json()
    preferred = client.post(
        ASK_URL,
        headers=headers,
        json={
            "question": "Which colleges and grants fit me?",
            "preferences": {"preferred_states": ["Maharashtra"]},
        },
    ).json()

    assert [c["name"] for c in plain["colleges"]] == ["Gujarat Polytechnic College"]
    assert [c["name"] for c in preferred["colleges"]] == [
        "Maharashtra Polytechnic College",
        "Gujarat Polytechnic College",
    ]
    assert [s["status"] for s in preferred["scholarships"]] == [
        s["status"] for s in plain["scholarships"]
    ]


def test_preferences_that_cannot_be_applied_yet_are_named(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(max_family_income=None))
    db_session.commit()

    body = client.post(
        ASK_URL,
        headers=headers,
        json={
            "question": "Which grant fits my budget?",
            "preferences": {"budget_limit": 50000, "hostel_required": True},
        },
    ).json()

    notes = " ".join(body["uncertainty"]).lower()
    assert "budget" in notes
    assert "hostel" in notes


def test_colleges_outside_the_student_state_or_course_level_are_not_offered(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add_all(
        [
            _college(),
            _college(name="Far State College", state="Kerala", city="Kochi"),
            _college(
                name="Postgraduate Only College",
                courses_offered="M.Tech",
                lateral_entry=False,
            ),
            _college(
                name="Unrecognised College",
                is_recognized=False,
            ),
        ]
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which diploma colleges fit me?"}
    ).json()

    assert [c["name"] for c in body["colleges"]] == ["Gujarat Polytechnic College"]
    assert body["colleges"][0]["evidence"]["kind"] == "local_directory_record"
    assert body["colleges"][0]["evidence"]["verified_at"] is None


def test_counsellor_answer_is_deterministic_and_repeatable(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers, family_income=300000)
    db_session.add_all([_scheme(), _college()])
    db_session.commit()

    payload = {"question": "Which diploma options fit me?"}
    first = client.post(ASK_URL, headers=headers, json=payload).json()
    second = client.post(ASK_URL, headers=headers, json=payload).json()

    assert first == second


def test_preference_words_are_not_reported_as_question_wording(client, db_session):
    headers = _auth_headers(client, db_session, email="pref-wording@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(title="Computer Science Grant"))
    db_session.commit()

    body = client.post(
        ASK_URL,
        headers=headers,
        json={
            "question": "What funding is available?",
            "preferences": {"preferred_branches": ["Computer Science"]},
        },
    ).json()

    reasons = " ".join(body["scholarships"][0]["why_relevant"]).lower()
    assert "saved preferences" in reasons
    assert "question wording" not in reasons


def test_question_words_are_reported_as_question_wording(client, db_session):
    headers = _auth_headers(client, db_session, email="question-wording@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(title="Computer Science Grant"))
    db_session.commit()

    body = client.post(
        ASK_URL,
        headers=headers,
        json={"question": "Which computer science grants exist for me?"},
    ).json()

    reasons = " ".join(body["scholarships"][0]["why_relevant"]).lower()
    assert "question wording" in reasons
    assert "saved preferences" not in reasons


def test_college_state_filtering_is_disclosed(client, db_session):
    headers = _auth_headers(client, db_session, email="state-disclosure@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add_all(
        [
            _college(),
            _college(name="Far State College", state="Kerala", city="Kochi"),
        ]
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which colleges fit me?"}
    ).json()

    assert {c["name"] for c in body["colleges"]} == {"Gujarat Polytechnic College"}
    notes = " ".join(body["uncertainty"]).lower()
    assert "limited to" in notes
    assert "gujarat" in notes
    assert "ordering only" not in notes


def test_college_level_filtering_is_disclosed(client, db_session):
    headers = _auth_headers(client, db_session, email="level-disclosure@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add_all(
        [
            _college(),
            _college(
                name="Postgraduate Only College",
                courses_offered="M.Tech",
                lateral_entry=False,
            ),
        ]
    )
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which colleges fit me?"}
    ).json()

    assert {c["name"] for c in body["colleges"]} == {"Gujarat Polytechnic College"}
    notes = " ".join(body["uncertainty"]).lower()
    assert "excluded" in notes
    assert "education level" in notes


def test_excluded_records_are_found_data_not_missing_data(client, db_session):
    """A decided `not_eligible` is data the directory holds; saying
    'insufficient_verified_data' while reporting an exclusion contradicts itself."""
    headers = _auth_headers(client, db_session, email="excluded-data@example.com")
    _save_profile(client, headers, family_income=300000)
    db_session.add(_scheme(title="SC Only Grant", category="SC"))
    db_session.commit()

    body = client.post(
        ASK_URL, headers=headers, json={"question": "Which options fit my profile?"}
    ).json()

    assert body["data_status"] == "found"
    assert body["not_eligible_count"] == 1
    assert not any("no verified data" in note.lower() for note in body["uncertainty"])
