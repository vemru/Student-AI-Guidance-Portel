"""POST /api/v1/recommendations keeps its old contract and exposes statuses.

The response shape is additive: `eligible`, `match_score`, `criteria[].name/
eligible/reason` and the endpoint's ranking behaviour stay as before, plus
`status`, `criteria[].status`, `criteria[].missing_inputs` and `status_counts`.
"""

from app.db import models


def _scheme(**overrides):
    values = {
        "title": "Open Grant",
        "provider": "Gov",
        "state": "All India",
        "education_level": "Diploma",
        "min_marks_percent": 50.0,
        "max_family_income": 600000,
        "category": "All",
        "pwd_only": False,
        "is_active": True,
    }
    values.update(overrides)
    return models.Scholarship(**values)


def _profile(**overrides):
    values = {
        "state": "Gujarat",
        "category": "General",
        "education_level": "Diploma",
        "marks_percent": 70.0,
        "family_income": 400000,
        "is_pwd": False,
    }
    values.update(overrides)
    return values


def test_missing_income_is_potentially_eligible_not_eligible(client, db_session):
    db_session.add(_scheme())
    db_session.commit()

    response = client.post("/api/v1/recommendations", json=_profile(family_income=None))

    assert response.status_code == 200
    body = response.json()
    assert body["eligible_count"] == 0
    assert body["status_counts"] == {"potentially_eligible": 1}

    match = body["results"][0]
    assert match["status"] == "potentially_eligible"
    assert match["eligible"] is False
    income = next(c for c in match["criteria"] if c["name"] == "Family Income")
    assert income["status"] == "insufficient_verified_data"
    assert income["missing_inputs"] == ["family_income"]


def test_gender_restricted_scheme_requires_gender(client, db_session):
    db_session.add(
        _scheme(
            title="Girls Only Grant",
            gender_eligibility="female",
            max_family_income=None,
        )
    )
    db_session.commit()

    missing = client.post("/api/v1/recommendations", json=_profile()).json()["results"][0]
    assert missing["status"] == "insufficient_verified_data"
    assert missing["eligible"] is False
    gender = next(c for c in missing["criteria"] if c["name"] == "Gender")
    assert gender["missing_inputs"] == ["gender"]

    matched = client.post(
        "/api/v1/recommendations", json=_profile(gender="female")
    ).json()["results"][0]
    assert matched["status"] == "eligible"

    mismatched = client.post(
        "/api/v1/recommendations", json=_profile(gender="male")
    ).json()["results"][0]
    assert mismatched["status"] == "not_eligible"


def test_eligible_only_excludes_potentially_eligible(client, db_session):
    db_session.add(_scheme())
    db_session.commit()

    undecided = client.post(
        "/api/v1/recommendations",
        json=_profile(family_income=None),
        params={"eligible_only": True},
    )
    assert undecided.json()["results"] == []
    assert undecided.json()["eligible_count"] == 0

    decided = client.post(
        "/api/v1/recommendations", json=_profile(), params={"eligible_only": True}
    )
    assert [m["title"] for m in decided.json()["results"]] == ["Open Grant"]
    assert decided.json()["results"][0]["status"] == "eligible"
    assert decided.json()["status_counts"] == {"eligible": 1}


def test_criterion_payload_keeps_legacy_keys(client, db_session):
    db_session.add(_scheme(category="SC"))
    db_session.commit()

    match = client.post("/api/v1/recommendations", json=_profile()).json()["results"][0]

    assert match["status"] == "not_eligible"
    assert match["eligible"] is False
    first = match["criteria"][0]
    assert {"name", "eligible", "reason", "status", "missing_inputs"} <= set(first)
    assert first["status"] == "eligible"
    assert first["missing_inputs"] == []


def test_recommendation_order_follows_status_then_score(db_session):
    """Ranking is eligible → potentially → insufficient → not eligible, then score.

    `get_recommendations` is the seam the counsellor reuses, so the ordering
    rule is asserted here directly; the legacy HTTP payload cannot express
    "not stated" for its required fields.
    """
    from app.services.recommendation import StudentProfile, get_recommendations

    profile = StudentProfile(
        state="Gujarat",
        category="General",
        education_level="Diploma",
        marks_percent=70.0,
        family_income=None,
        is_pwd=False,
    )
    schemes = [
        _scheme(title="Other State Scheme", state="Maharashtra"),  # fail 20 + unknown 7.5
        _scheme(title="Unrecorded Rules", state=None, category=None),  # unknown 10 + 10 + 7.5
        _scheme(title="Awaiting Your Income"),  # unknown 7.5 -> 92.5
        _scheme(title="Decided Open", max_family_income=None),  # 100.0
    ]

    matches = get_recommendations(profile, schemes, top_n=20)

    assert [m.title for m in matches] == [
        "Decided Open",
        "Awaiting Your Income",
        "Unrecorded Rules",
        "Other State Scheme",
    ]
    assert [m.status for m in matches] == [
        "eligible",
        "potentially_eligible",
        "insufficient_verified_data",
        "not_eligible",
    ]
    # Equal scores on purpose: only the status rank separates these two.
    assert [m.match_score for m in matches] == [100.0, 92.5, 72.5, 72.5]
