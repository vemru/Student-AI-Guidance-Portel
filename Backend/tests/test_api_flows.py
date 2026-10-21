"""API flow specs: admin writes, scoring, guidance fallback, sync idempotency.

Every test goes through HTTP (TestClient) and asserts on responses only —
never the DB, never internals. The only mocked boundary is OpenRouter,
which is an external API (or absent entirely: these flows run keyless).
"""

from unittest.mock import patch

from app.core import security
from app.db import models
from app.services import embeddings as emb

ADMIN_EMAIL = "flows-admin@example.com"
ADMIN_PASS = "adminpass123"


def _admin_headers(db_session, client):
    db_session.add(
        models.User(
            email=ADMIN_EMAIL,
            hashed_password=security.hash_password(ADMIN_PASS),
            is_superuser=True,
        )
    )
    db_session.commit()
    login = client.post(
        "/api/v1/auth/login",
        data={"username": ADMIN_EMAIL, "password": ADMIN_PASS},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_admin_can_create_read_and_update_scholarship(client, db_session):
    headers = _admin_headers(db_session, client)

    created = client.post(
        "/api/v1/scholarships",
        json={
            "title": "Flow Pragati Grant",
            "provider": "AICTE",
            "description": "support for girls in diploma engineering",
            "state": "All India",
            "education_level": "Diploma",
            "min_marks_percent": 60.0,
            "max_family_income": 800000,
            "category": "All",
            "pwd_only": False,
            "amount": "₹50,000 per annum",
            "deadline": "2026-12-31",
            "apply_link": "https://scholarships.gov.in",
            "is_active": True,
        },
        headers=headers,
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    fetched = client.get(f"/api/v1/scholarships/{sid}")
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Flow Pragati Grant"

    patched = client.patch(
        f"/api/v1/scholarships/{sid}",
        json={"amount": "₹75,000 per annum"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["amount"] == "₹75,000 per annum"

    # New row is findable through the public search seam (keyword fallback).
    # Keyless => hermetic: no live OpenRouter call, no quota burn.
    with patch.object(emb.settings, "openrouter_api_key", ""):
        found = client.get("/api/v1/scholarships/semantic", params={"q": "girls"})
    assert found.status_code == 200
    assert "Flow Pragati Grant" in {d["title"] for d in found.json()["data"]}


def test_admin_can_create_read_and_update_college(client, db_session):
    headers = _admin_headers(db_session, client)

    created = client.post(
        "/api/v1/colleges",
        json={
            "name": "Flow Lateral College",
            "state": "Gujarat",
            "city": "Ahmedabad",
            "courses_offered": "B.E. Computer Engineering",
            "is_recognized": True,
            "eligibility_notes": "diploma lateral entry supported via ACPC",
            "entrance_exams": "GUJCET via ACPC",
        },
        headers=headers,
    )
    assert created.status_code == 201
    cid = created.json()["id"]

    fetched = client.get(f"/api/v1/colleges/{cid}")
    assert fetched.status_code == 200
    assert fetched.json()["city"] == "Ahmedabad"

    patched = client.patch(
        f"/api/v1/colleges/{cid}",
        json={"city": "Surat"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["city"] == "Surat"

    # Colleges previously had no search at all; the new seam must find it.
    with patch.object(emb.settings, "openrouter_api_key", ""):
        found = client.get("/api/v1/colleges/semantic", params={"q": "lateral"})
    assert found.status_code == 200
    assert "Flow Lateral College" in {d["name"] for d in found.json()["data"]}


def test_non_admin_cannot_create_scholarship(client, db_session):
    db_session.add(
        models.User(
            email="plain@example.com",
            hashed_password=security.hash_password("securepass123"),
        )
    )
    db_session.commit()
    login = client.post(
        "/api/v1/auth/login",
        data={"username": "plain@example.com", "password": "securepass123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    denied = client.post(
        "/api/v1/scholarships",
        json={
            "title": "Nope",
            "state": "All India",
            "education_level": "Diploma",
            "min_marks_percent": 0.0,
            "category": "All",
            "pwd_only": False,
            "is_active": True,
        },
        headers=headers,
    )
    assert denied.status_code == 403


def test_recommendations_rank_filter_and_limit(client, db_session):
    db_session.add_all(
        [
            models.Scholarship(
                title="Flow Open Grant",
                provider="Gov",
                state="Gujarat",
                education_level="Diploma",
                min_marks_percent=50.0,
                max_family_income=600000,
                category="All",
                pwd_only=False,
                is_active=True,
            ),
            models.Scholarship(
                title="Flow SC Only Grant",
                provider="Gov",
                state="Gujarat",
                education_level="Diploma",
                min_marks_percent=50.0,
                max_family_income=600000,
                category="SC",
                pwd_only=False,
                is_active=True,
            ),
        ]
    )
    db_session.commit()
    profile = {
        "state": "Gujarat",
        "category": "General",
        "education_level": "Diploma",
        "marks_percent": 70.0,
        "family_income": 400000,
        "is_pwd": False,
    }
    full = client.post("/api/v1/recommendations", json=profile)
    assert full.status_code == 200
    titles = [r["title"] for r in full.json()["results"]]
    assert titles[0] == "Flow Open Grant"  # eligible outranks category-mismatched
    sc_only = next(r for r in full.json()["results"] if r["title"] == "Flow SC Only Grant")
    assert sc_only["eligible"] is False

    eligible_only = client.post(
        "/api/v1/recommendations", json=profile, params={"eligible_only": True}
    )
    assert {r["title"] for r in eligible_only.json()["results"]} == {"Flow Open Grant"}

    limited = client.post("/api/v1/recommendations", json=profile, params={"top_n": 1})
    assert limited.json()["results"] == full.json()["results"][:1]


def test_semantic_falls_back_on_cold_start(client, db_session):
    """Query embeds fine but no rows have vectors yet => keyword results."""
    db_session.add(
        models.Scholarship(
            title="Cold Start Grant",
            description="support for girls in diploma engineering",
            state="All India",
            education_level="Diploma",
            min_marks_percent=10.0,
            category="All",
            pwd_only=False,
            is_active=True,
        )
    )
    db_session.commit()
    fake_qvec = [1.0] + [0.0] * 1023
    with patch.object(emb, "embed_query", return_value=fake_qvec):
        found = client.get("/api/v1/scholarships/semantic", params={"q": "girls"})
    assert found.status_code == 200
    body = found.json()
    assert body["provider"] == "keyword-fallback"
    assert "Cold Start Grant" in {d["title"] for d in body["data"]}


def test_guidance_without_embeddings_names_eligible_scheme(client, db_session):
    db_session.add(
        models.Scholarship(
            title="Flow Template Grant",
            provider="Gov",
            amount="₹20,000 per annum",
            deadline="2026-12-31",
            apply_link="https://example.com/apply",
            state="Gujarat",
            education_level="Diploma",
            min_marks_percent=50.0,
            category="All",
            pwd_only=False,
            is_active=True,
        )
    )
    db_session.commit()
    with patch.object(emb.settings, "openrouter_api_key", ""), patch.object(
        emb.settings, "ollama_enabled", False
    ), patch.object(emb.settings, "gemini_api_key", ""):
        r = client.post(
            "/api/v1/recommendations/guidance",
            json={
                "profile": {
                    "state": "Gujarat",
                    "category": "General",
                    "education_level": "Diploma",
                    "marks_percent": 70.0,
                    "family_income": 400000,
                    "is_pwd": False,
                },
                "question": "which scholarship should I apply for first?",
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["provider"] == "template"
    assert body["ai_powered"] is False
    assert "Flow Template Grant" in body["response"]


def test_external_sync_twice_second_adds_nothing(client, db_session):
    headers = _admin_headers(db_session, client)
    with patch.object(emb.settings, "openrouter_api_key", ""):
        first = client.post("/api/v1/external/sync", headers=headers)
        assert first.status_code == 200
        assert first.json()["details"]["new_scholarships_synced"] > 0

        second = client.post("/api/v1/external/sync", headers=headers)
    assert second.status_code == 200
    details = second.json()["details"]
    assert details["new_scholarships_synced"] == 0
    assert details["new_colleges_synced"] == 0


def test_build_prompt_omits_sensitive_profile_data():
    from app.services.ai_guidance import _build_prompt
    from app.services.recommendation import ScholarshipMatch, StudentProfile

    profile = StudentProfile(
        state="Karnataka",
        category="CategorySentinelVal",
        education_level="UG",
        marks_percent=87.123,
        family_income=271828,
        is_pwd=True,
        gender="GenderSentinelVal",
    )
    matches = [
        ScholarshipMatch(
            scholarship_id=1,
            title="General Merit Scholarship",
            provider="Govt Agency",
            amount="₹50,000",
            deadline="2026-12-31",
            apply_link="https://scholarships.gov.in/apply",
            match_score=100.0,
            eligible=True,
            status="eligible",
        ),
        ScholarshipMatch(
            scholarship_id=2,
            title="State Research Grant",
            provider="State Dept",
            amount="₹25,000",
            deadline="2026-11-30",
            apply_link="https://state.gov.in/grant",
            match_score=75.0,
            eligible=False,
            status="potentially_eligible",
        ),
    ]

    prompt = _build_prompt(
        profile=profile,
        question="How do I apply?",
        top_matches=matches,
    )

    # Sentinel profile values must never appear in prompt
    assert "271828" not in prompt
    assert "87.123" not in prompt
    assert "CategorySentinelVal" not in prompt
    assert "GenderSentinelVal" not in prompt

    # Profile block header and sensitive labels must never appear
    assert "## Student Profile" not in prompt
    assert "Annual Family Income" not in prompt
    assert "Academic Marks" not in prompt

    # Status strings, scheme details, citations, and guidance rules must appear
    assert "Status: eligible" in prompt
    assert "Status: potentially_eligible" in prompt
    assert "General Merit Scholarship" in prompt
    assert "https://scholarships.gov.in/apply" in prompt
    assert "must NEVER be phrased as 'you can apply'" in prompt


def test_build_prompt_requires_caveat_for_unverified_schemes():
    from app.services.ai_guidance import _build_prompt
    from app.services.recommendation import ScholarshipMatch, StudentProfile

    profile = StudentProfile(state="Gujarat", education_level="Diploma")
    matches = [
        ScholarshipMatch(
            scholarship_id=1,
            title="Unverified Scheme",
            provider="Portal Row",
            amount=None,
            deadline=None,
            apply_link=None,
            match_score=90.0,
            eligible=True,
            status="eligible",
            is_verified=False,
        ),
        ScholarshipMatch(
            scholarship_id=2,
            title="Fact-Backed Scheme",
            provider="NSP",
            amount="₹25,000",
            deadline="2026-12-31",
            apply_link="https://scholarships.gov.in/apply",
            match_score=95.0,
            eligible=True,
            status="eligible",
            is_verified=True,
        ),
    ]

    prompt = _build_prompt(profile=profile, question="Which schemes can I apply for?", top_matches=matches)

    # Each scheme carries its verification state into the prompt.
    assert "Status: eligible, Verified: no" in prompt
    assert "Status: eligible, Verified: yes" in prompt

    # The LLM is instructed to caveat unverified schemes and to withhold
    # "you can apply" phrasing unless the caveat is included.
    assert "unverified portal directory" in prompt
    assert "must not say 'you can apply' without that caveat" in prompt


def test_external_sync_message_does_not_claim_live_government_sync(client, db_session):
    headers = _admin_headers(db_session, client)
    with patch.object(emb.settings, "openrouter_api_key", ""):
        res = client.post("/api/v1/external/sync", headers=headers)
    assert res.status_code == 200
    body = res.json()
    message = body.get("message", "")
    details = body.get("details", {})
    source = details.get("source", "")

    # Message must explicitly indicate local fixture data and NOT claim live government sync
    assert "not a live government" in message.lower() or "not a live" in message.lower()
    assert "national scholarship portal (nsp) and state dbt" not in message.lower()
    assert "real_data.json" in message
    assert "real_data.json" in source
