"""Verified-fact evidence module: fail-closed writes, allowlisted sources,
and the read seam that lets verified values override directory fields.

Hermetic specs. The allowlist is exact-host/subdomain matching only — no
substring tricks — and ``record_verified_fact`` refuses to write unless the
source is official, permitted, on the allowlist, in-scope, and the subject
row exists.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.core import security
from app.db import models
from app.services import evidence as ev

RECOMMEND_URL = "/api/v1/recommendations"
ASK_URL = "/api/v1/counsellor/ask"
PROFILE_URL = "/api/v1/students/me/profile"
PASSWORD = "securepass123"
OFFICIAL_URL = "https://scholarships.gov.in/apply/page"


def _scholarship(**overrides):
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


def _record(db, **overrides):
    fact_key = overrides.get("fact_key", "max_family_income")
    subject_type = overrides.get("subject_type", "scholarship")
    values = {
        "subject_type": subject_type,
        "subject_id": None,  # set by caller after commit
        "fact_key": fact_key,
        "value": 300000,
        "url": OFFICIAL_URL,
        "content": "Post-matric support: family income ceiling ₹3,00,000.",
        "authority_scope": [f"{subject_type}.{fact_key}"],
        "publisher": "National Scholarship Portal",
    }
    values.update(overrides)
    return ev.record_verified_fact(db, **values)


def _record_all_eligibility_facts(db, scholarship_id, **overrides):
    defaults = {
        "state": "All India",
        "education_level": "Diploma",
        "min_marks_percent": 50.0,
        "max_family_income": 300000,
        "category": "All",
        "pwd_only": False,
        "gender_eligibility": "all",
    }
    defaults.update(overrides)
    facts = {}
    for key, val in defaults.items():
        facts[key] = _record(
            db,
            subject_id=scholarship_id,
            fact_key=key,
            value=val,
            authority_scope=[f"scholarship.{key}"],
        )
    return facts


def _auth_headers(client, db_session, email="evidence-student@example.com"):
    db_session.add(
        models.User(
            email=email,
            hashed_password=security.hash_password(PASSWORD),
            full_name="Evidence Student",
        )
    )
    db_session.commit()
    login = client.post("/api/v1/auth/login", data={"username": email, "password": PASSWORD})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _save_profile(client, headers, **overrides):
    payload = {
        "education_level": "Diploma",
        "domicile_state": "Gujarat",
        "category": "General",
        "marks_percent": 70.0,
        "family_income": 250000,
        "is_pwd": False,
    }
    payload.update(overrides)
    saved = client.put(PROFILE_URL, headers=headers, json=payload)
    assert saved.status_code == 200


# --- allowlist --------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://scholarships.gov.in/page",                  # not https
    "ftp://scholarships.gov.in/page",                   # not https
    "https://gtu.ac.in.evil.com/page",                  # lookalike suffix host
    "https://eviljacpcldce.ac.in/page",                 # lookalike prefix host
    "https://scholarships.gov.in.evil.com/apply",       # exact host + evil suffix
    "https://scholarships.gov.in@evil.com/apply",       # userinfo: real host is evil.com
    "https://user:pass@acpc.gujarat.gov.in/x",          # userinfo with password
    "https://evil.com/acpc.gujarat.gov.in",             # substring, not a host
    "https://in/page",                                  # no usable host
])
def test_validate_official_url_rejects_untrusted_urls(url):
    with pytest.raises(ValueError):
        ev.validate_official_url(url)


@pytest.mark.parametrize("url", [
    "https://scholarships.gov.in/x",
    "https://acpc.gujarat.gov.in/x",
    "https://jacpcldce.ac.in/x",
    "https://gujacpc.admissions.nic.in/x",
    "https://portals.jacpcldce.ac.in/x",                # subdomain of allowlisted host
])
def test_validate_official_url_accepts_allowlisted_hosts(url):
    assert ev.validate_official_url(url) == url


# --- record_verified_fact guards --------------------------------------------

def test_record_verified_fact_requires_official_source_class(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="official source"):
        _record(db_session, subject_id=scholarship.id, source_class="community")


def test_record_verified_fact_requires_permitted_terms(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="permitted"):
        _record(db_session, subject_id=scholarship.id, terms_status="denied")


def test_record_verified_fact_rejects_non_allowlisted_host(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="allowlisted"):
        _record(
            db_session,
            subject_id=scholarship.id,
            url="https://gtu.ac.in.evil.com/notice",
        )
    assert db_session.query(models.EvidenceSource).count() == 0
    assert db_session.query(models.VerifiedFact).count() == 0


def test_record_verified_fact_rejects_unknown_fact_key(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="Unknown fact_key"):
        _record(db_session, subject_id=scholarship.id, fact_key="family_income_limit")


def test_record_verified_fact_rejects_key_for_wrong_subject_type(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="does not apply"):
        _record(db_session, subject_id=scholarship.id, fact_key="lateral_entry")


@pytest.mark.parametrize("fact_key,value", [
    ("max_family_income", "300000"),   # string instead of int
    ("max_family_income", True),       # bool is not an int here
    ("min_marks_percent", "75"),       # string instead of number
    ("pwd_only", 1),                   # int instead of bool
    ("category", ["SC", 4]),           # list with a non-string
    ("deadline", 20261231),            # int instead of string
])
def test_record_validates_value_type_per_key(db_session, fact_key, value):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="does not accept"):
        _record(db_session, subject_id=scholarship.id, fact_key=fact_key, value=value)


def test_record_requires_existing_subject_row(db_session):
    with pytest.raises(ValueError, match="No scholarship row"):
        _record(db_session, subject_id=999999)


def test_record_rejects_fact_key_outside_authority_scope(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="authority_scope"):
        _record(
            db_session,
            subject_id=scholarship.id,
            authority_scope=["college.admission_url"],
        )
    assert db_session.query(models.VerifiedFact).count() == 0


def test_record_rejects_wildcard_in_authority_scope(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    with pytest.raises(ValueError, match="Wildcards are not permitted in authority_scope"):
        _record(
            db_session,
            subject_id=scholarship.id,
            authority_scope=["scholarship.*"],
        )
    with pytest.raises(ValueError, match="Wildcards are not permitted in authority_scope"):
        _record(
            db_session,
            subject_id=scholarship.id,
            authority_scope=["*"],
        )
    assert db_session.query(models.VerifiedFact).count() == 0


def test_record_stores_value_wrapped_and_resolves_unwrapped(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    fact = _record(db_session, subject_id=scholarship.id, value=300000)
    assert fact.value_json == {"value": 300000}

    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.verified is False  # only 1 of 7 eligibility keys verified
    assert resolved.facts == {"max_family_income": 300000}
    assert resolved.view.max_family_income == 300000
    assert resolved.view.is_verified is False
    assert resolved.view.is_field_verified("max_family_income") is True
    assert resolved.view.is_field_verified("state") is False
    # Untouched fields still come from the stored row.
    assert resolved.view.title == "Open Diploma Grant"
    assert resolved.view.state == "All India"


def test_explicit_none_value_survives_json_and_overrides(db_session):
    db_session.add(_scholarship(deadline="2026-12-31"))
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    fact = _record(
        db_session,
        subject_id=scholarship.id,
        fact_key="deadline",
        value=None,
        content="The current cycle deadline has not been published yet.",
    )
    assert fact.value_json == {"value": None}

    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.facts == {"deadline": None}
    assert resolved.view.deadline is None


def test_category_list_fact_is_joined_for_the_eligibility_engine(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    _record(
        db_session,
        subject_id=scholarship.id,
        fact_key="category",
        value=["SC", "ST"],
        content="Reserved for Scheduled Caste and Scheduled Tribe candidates.",
    )
    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.view.category == "SC/ST"


def test_resolved_view_is_read_only(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    with pytest.raises(AttributeError):
        resolved.view.state = "Karnataka"


# --- evidence source reuse (fix 5) ------------------------------------------

def test_repeated_fetch_of_same_content_reuses_source_row(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    first = _record(db_session, subject_id=scholarship.id)
    second = _record(
        db_session,
        subject_id=scholarship.id,
        fact_key="deadline",
        value="2027-03-31",
    )
    assert first.evidence_source_id == second.evidence_source_id
    assert db_session.query(models.EvidenceSource).count() == 1


def test_changed_content_creates_a_second_source_row(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    first = _record(db_session, subject_id=scholarship.id)
    second = _record(
        db_session,
        subject_id=scholarship.id,
        fact_key="max_family_income",
        value=250000,
        content="Revised: family income ceiling ₹2,50,000.",
    )
    assert first.evidence_source_id != second.evidence_source_id
    assert db_session.query(models.EvidenceSource).count() == 2


# --- supersede + partial unique index ---------------------------------------

def test_new_current_fact_supersedes_the_previous_one(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    first = _record(db_session, subject_id=scholarship.id, value=300000)
    second = _record(db_session, subject_id=scholarship.id, value=250000)

    db_session.refresh(first)
    assert first.verification_status == "superseded"
    assert first.effective_to is not None
    assert second.verification_status == "current"
    assert second.supersedes_fact_id == first.id

    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.view.max_family_income == 250000


def test_partial_unique_index_blocks_two_current_facts(db_session):
    from sqlalchemy.exc import IntegrityError

    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    _record(db_session, subject_id=scholarship.id, value=300000)

    # Bypass the service's supersede step to prove the index itself refuses.
    source = db_session.query(models.EvidenceSource).one()
    db_session.add(
        models.VerifiedFact(
            subject_type="scholarship",
            subject_id=scholarship.id,
            fact_key="max_family_income",
            value_json={"value": 100000},
            evidence_source_id=source.id,
            verification_status="current",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# --- read seam (fix 7): academic-year preference + expiry -------------------

def test_resolver_prefers_matching_year_then_cycle_independent(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    _record(
        db_session,
        subject_id=scholarship.id,
        fact_key="deadline",
        value="2026-12-31",
        content="Cycle-independent deadline.",
    )
    _record(
        db_session,
        subject_id=scholarship.id,
        fact_key="deadline",
        value="2027-03-31",
        content="2026-27 cycle deadline.",
        academic_year="2026-27",
    )

    for_year = ev.resolve_opportunity(
        db_session, scholarship, subject_type="scholarship", academic_year="2026-27"
    )
    assert for_year.view.deadline == "2027-03-31"

    no_year = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert no_year.view.deadline == "2026-12-31"

    other_year = ev.resolve_opportunity(
        db_session, scholarship, subject_type="scholarship", academic_year="2027-28"
    )
    # No 2027-28 fact: the cycle-independent one applies.
    assert other_year.view.deadline == "2026-12-31"


def test_resolver_ignores_expired_facts(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    _record(
        db_session,
        subject_id=scholarship.id,
        value=300000,
        effective_to=datetime.now(timezone.utc) - timedelta(days=1),
        content="Ceiling that lapsed last cycle.",
    )
    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.verified is False
    assert resolved.view.max_family_income == 600000  # stored row, unchanged


def test_resolver_ignores_non_current_facts(db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    fact = _record(db_session, subject_id=scholarship.id, value=300000)

    fact.verification_status = "disputed"
    db_session.commit()

    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.verified is False
    assert resolved.view.max_family_income == 600000


# --- API surfaces: is_verified + unverified caveat (fix 9) ------------------

def test_recommendations_reports_unverified_scheme_with_caveat(client, db_session):
    db_session.add(_scholarship())
    db_session.commit()

    response = client.post(
        RECOMMEND_URL,
        json={
            "state": "Gujarat",
            "category": "General",
            "education_level": "Diploma",
            "marks_percent": 70.0,
            "family_income": 250000,
            "is_pwd": False,
        },
    )

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["is_verified"] is False
    assert any(ev.UNVERIFIED_DIRECTORY_CAVEAT in tip for tip in result["tips"])


def test_recommendations_marks_a_fact_backed_scheme_verified(client, db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    _record_all_eligibility_facts(db_session, scholarship.id, max_family_income=300000)

    response = client.post(
        RECOMMEND_URL,
        json={
            "state": "Gujarat",
            "category": "General",
            "education_level": "Diploma",
            "marks_percent": 70.0,
            "family_income": 250000,
            "is_pwd": False,
        },
    )

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["is_verified"] is True
    assert not any(ev.UNVERIFIED_DIRECTORY_CAVEAT in tip for tip in result["tips"])
    assert all(c["is_verified"] is True for c in result["criteria"])


def test_recommendations_partial_facts_leaves_scheme_unverified(client, db_session):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    _record(db_session, subject_id=scholarship.id, value=300000)

    response = client.post(
        RECOMMEND_URL,
        json={
            "state": "Gujarat",
            "category": "General",
            "education_level": "Diploma",
            "marks_percent": 70.0,
            "family_income": 250000,
            "is_pwd": False,
        },
    )

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["is_verified"] is False
    assert any(ev.UNVERIFIED_DIRECTORY_CAVEAT in tip for tip in result["tips"])
    income_crit = next(c for c in result["criteria"] if c["name"] == "Family Income")
    assert income_crit["is_verified"] is True
    marks_crit = next(c for c in result["criteria"] if c["name"] == "Marks")
    assert marks_crit["is_verified"] is False


def test_counsellor_marks_unverified_scheme_with_caveat(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers)
    db_session.add(_scholarship())
    db_session.commit()

    response = client.post(
        ASK_URL, headers=headers, json={"question": "Which diploma scholarships fit me?"}
    )

    assert response.status_code == 200
    scholarship = response.json()["scholarships"][0]
    assert scholarship["is_verified"] is False
    assert ev.UNVERIFIED_DIRECTORY_CAVEAT in scholarship["uncertainty"]
    assert scholarship["evidence"]["kind"] == "local_directory_record"


def test_counsellor_marks_fact_backed_scheme_verified(client, db_session):
    headers = _auth_headers(client, db_session)
    _save_profile(client, headers)
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    _record_all_eligibility_facts(db_session, scholarship.id, max_family_income=300000)

    response = client.post(
        ASK_URL, headers=headers, json={"question": "Which diploma scholarships fit me?"}
    )

    assert response.status_code == 200
    body = response.json()["scholarships"][0]
    assert body["is_verified"] is True
    assert body["evidence"]["kind"] == "verified_fact"
    assert body["evidence"]["authority"] == "official_source"
    assert body["evidence"]["url"] == OFFICIAL_URL
    assert all(c["is_verified"] is True for c in body["criteria"])
    income = next(c for c in body["criteria"] if c["name"] == "Family Income")
    assert income["status"] == "eligible"
    assert "300,000" in income["reason"]


def test_evidence_view_from_fact_maps_the_verified_fact(db_session):
    from app.api.routers.counsellor import EvidenceView

    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    fact = _record(db_session, subject_id=scholarship.id, value=300000)
    source = db_session.query(models.EvidenceSource).one()

    view = EvidenceView.from_fact(fact, source)
    assert view.kind == "verified_fact"
    assert view.authority == "official_source"
    assert view.url == OFFICIAL_URL
    assert view.verified_at == fact.verified_at
    assert view.academic_year == "cycle_independent"


def test_unlimited_income_evaluates_as_eligible_without_numeric_crash(db_session):
    from app.services.eligibility import StudentProfile, evaluate, EligibilityStatus

    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()
    _record(db_session, subject_id=scholarship.id, fact_key="max_family_income", value="unlimited")

    resolved = ev.resolve_opportunity(db_session, scholarship, subject_type="scholarship")
    assert resolved.view.max_family_income == "unlimited"

    # Profile with high income (₹1 Crore)
    rich_student = StudentProfile(
        state="All India", education_level="Diploma", marks_percent=60.0,
        family_income=10_000_000, category="All", is_pwd=False, gender="male"
    )
    assessment = evaluate(rich_student, resolved.view)
    income_crit = assessment.criterion("Family Income")
    assert income_crit.status is EligibilityStatus.ELIGIBLE
    assert income_crit.reason == "Official rules confirm no family income limit"
    assert income_crit.is_verified is True

    # Profile with None income
    unknown_income_student = StudentProfile(
        state="All India", education_level="Diploma", marks_percent=60.0,
        family_income=None, category="All", is_pwd=False, gender="female"
    )
    assessment2 = evaluate(unknown_income_student, resolved.view)
    income_crit2 = assessment2.criterion("Family Income")
    assert income_crit2.status is EligibilityStatus.ELIGIBLE
    assert income_crit2.reason == "Official rules confirm no family income limit"
    assert income_crit2.is_verified is True


@pytest.mark.parametrize("key", list(ev.SCHOLARSHIP_ELIGIBILITY_KEYS))
def test_record_verified_fact_rejects_null_for_eligibility_keys(db_session, key):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    with pytest.raises(ValueError, match="cannot be null"):
        _record(db_session, subject_id=scholarship.id, fact_key=key, value=None)


@pytest.mark.parametrize("key,value", [
    ("max_family_income", -1),
    ("max_family_income", "no_limit"),
    ("min_marks_percent", -1),
    ("state", "no_limit"),
    ("category", "no_limit"),
    ("category", -1),
    ("gender_eligibility", "no_limit"),
])
def test_record_verified_fact_rejects_sentinel_negative_and_no_limit(db_session, key, value):
    db_session.add(_scholarship())
    db_session.commit()
    scholarship = db_session.query(models.Scholarship).one()

    with pytest.raises(ValueError):
        _record(db_session, subject_id=scholarship.id, fact_key=key, value=value)
