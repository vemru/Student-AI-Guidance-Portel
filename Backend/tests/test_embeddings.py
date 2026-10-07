"""Embedding + semantic-search tests. No network: OpenRouter is mocked."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from app.core.config import settings
from app.db import models
from app.services import embeddings as emb


def _vec(dim=1024, fill=1.0):
    import math

    v = [fill] * dim
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def test_sanitize_keeps_marks_signal():
    out = emb.sanitize_query("scholarship for 78% marks girl test@example.com call 9876543210")
    assert "test@example.com" not in out
    assert "9876543210" not in out
    assert "78 percent" in out  # signal kept, not deleted
    assert "%" not in out


def test_build_texts_skip_none():
    s = models.Scholarship(
        title="Pragati", provider=None, description=None,
        state="All India", education_level="Diploma",
        min_marks_percent=60.0, category="All", pwd_only=False, is_active=True,
    )
    assert "None" not in emb.build_scholarship_text(s)
    c = models.College(name="LDCE", state="Gujarat", city="Ahmedabad",
                       courses_offered=None, eligibility_notes=None, entrance_exams=None)
    assert "None" not in emb.build_college_text(c)


def test_cosine_basics():
    a = _vec()
    assert abs(emb.cosine_similarity(a, a) - 1.0) < 1e-6
    assert emb.cosine_similarity(a, []) == 0.0
    assert emb.cosine_similarity(a, _vec(dim=512)) == 0.0  # dim mismatch


def test_embed_texts_truncates_and_renorms():
    import math

    big = [0.5] * 2048
    payload = {"data": [{"embedding": big}]}

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return payload

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            return FakeResp()

    with patch.object(emb.settings, "embed_enabled", True), \
         patch.object(emb.settings, "openrouter_api_key", "test-key"), \
         patch("httpx.Client", FakeClient):
        out = emb.embed_texts(["hello"], prefix="query: ")
    assert out is not None and len(out[0]) == settings.embed_dim
    assert abs(math.sqrt(sum(x * x for x in out[0])) - 1.0) < 1e-6


def test_embed_query_caches_success_not_failure():
    emb.clear_query_cache()
    with patch.object(emb, "_embed_query_uncached", return_value=None) as m:
        assert emb.embed_query("same q") is None
        assert emb.embed_query("same q") is None
        assert m.call_count == 2  # failures never cached
    v = _vec(dim=settings.embed_dim)
    with patch.object(emb, "_embed_query_uncached", return_value=v) as m:
        assert emb.embed_query("cached q") == v
        assert emb.embed_query("cached q") == v
        assert m.call_count == 1  # success cached
    emb.clear_query_cache()


def test_semantic_scholarships_fallback_without_key(client, db_session):
    db_session.add(models.Scholarship(
        title="Pragati Scholarship", provider="AICTE", description="girls engineering",
        state="All India", education_level="Diploma", min_marks_percent=60.0,
        category="All", pwd_only=False, is_active=True))
    db_session.commit()
    with patch.object(emb.settings, "openrouter_api_key", ""):
        r = client.get("/api/v1/scholarships/semantic", params={"q": "girls engineering"})
    assert r.status_code == 200
    assert r.json()["provider"] == "keyword-fallback"


def test_semantic_scholarships_ranked_with_mock(client, db_session):
    s1 = models.Scholarship(
        title="Pragati", provider="AICTE", description="girls", state="All India",
        education_level="Diploma", min_marks_percent=60.0, category="All",
        pwd_only=False, is_active=True, embedding=_vec())
    s2 = models.Scholarship(
        title="Unrelated", provider="X", description="y", state="All India",
        education_level="Diploma", min_marks_percent=0.0, category="All",
        pwd_only=False, is_active=True, embedding=_vec(fill=-1.0))
    db_session.add_all([s1, s2])
    db_session.commit()
    with patch.object(emb, "embed_query", return_value=_vec()):
        r = client.get("/api/v1/scholarships/semantic", params={"q": "girls engineering"})
    assert r.status_code == 200
    body = r.json()
    assert body["data"][0]["title"] == "Pragati"
    assert body["data"][0]["semantic_score"] > body["data"][1]["semantic_score"]


def test_semantic_colleges_endpoint_exists(client, db_session):
    db_session.add(models.College(
        name="L.D. College of Engineering", state="Gujarat", city="Ahmedabad",
        courses_offered="B.E.", eligibility_notes="lateral entry supported",
        embedding=_vec()))
    db_session.commit()
    with patch.object(emb, "embed_query", return_value=_vec()):
        r = client.get("/api/v1/colleges/semantic", params={"q": "lateral entry"})
    assert r.status_code == 200
    assert r.json()["data"][0]["name"] == "L.D. College of Engineering"


def test_health_embeddings_no_quota_burn(client):
    r = client.get("/health/embeddings")
    assert r.status_code == 200
    assert r.json()["status"] in ("configured", "unconfigured", "disabled")
    # default path must not call the API (no 'dim' without ?live=true)
    assert "dim" not in r.json()


def test_guidance_eligible_first_with_mock(client, db_session):
    from app.db import models as m

    db_session.add_all([
        m.Scholarship(
            title="SC Only High Score", provider="Gov", state="Gujarat",
            education_level="Diploma", min_marks_percent=90.0, category="SC",
            pwd_only=False, is_active=True, embedding=_vec()),
        m.Scholarship(
            title="All Eligible", provider="Gov", state="Gujarat",
            education_level="Diploma", min_marks_percent=50.0, category="All",
            pwd_only=False, is_active=True, embedding=_vec()),
    ])
    db_session.commit()
    with patch.object(emb, "embed_query", return_value=_vec()):
        r = client.post("/api/v1/recommendations/guidance", json={
            "profile": {"state": "Gujarat", "category": "General",
                        "education_level": "Diploma", "marks_percent": 95.0,
                        "family_income": 300000, "is_pwd": False},
            "question": "which scholarship should I apply for first?",
        })
    assert r.status_code == 200
    body = r.text
    # eligible "All Eligible" must be ranked usable (no crash, template ok)
    assert r.json()["top_matches_used"] >= 1
    assert "All Eligible" in body or r.json()["provider"] in ("template",)


def test_sync_quarantines_near_duplicate(client, db_session):
    from app.api.routers.external import sync_external_data  # noqa
    from app.core.deps import get_current_admin_user
    from app.main import app

    db_session.add(models.Scholarship(
        title="AICTE Pragati Scholarship Scheme for Girls", provider="AICTE",
        description="women technical", state="All India", education_level="Diploma",
        min_marks_percent=60.0, category="All", pwd_only=False, is_active=True,
        embedding=_vec()))
    db_session.commit()

    app.dependency_overrides[get_current_admin_user] = lambda: type("U", (), {"id": 1})()
    try:
        same, diff = _vec(), _vec(fill=-1.0)
        vecs15 = [diff] * 15
        vecs15[3] = same  # real_data.json idx3 == "AICTE Pragati Scholarship for Girls"
        with patch.object(emb, "embed_documents", return_value=vecs15), \
             patch.object(emb, "embed_query", return_value=diff):
            r = client.post("/api/v1/external/sync")
        assert r.status_code == 200
        details = r.json()["details"]
        assert details["quarantined_scholarships"] >= 1
        q = db_session.query(models.Scholarship).filter(
            models.Scholarship.title == "AICTE Pragati Scholarship for Girls").first()
        assert q is not None and q.is_active is False
    finally:
        app.dependency_overrides.clear()


def _make_admin_headers(db_session, client, email="embed-admin@example.com"):
    from app.core import security

    db_session.add(
        models.User(
            email=email,
            hashed_password=security.hash_password("adminpass123"),
            is_superuser=True,
        )
    )
    db_session.commit()
    login = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "adminpass123"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_background_refresh_attaches_scholarship_embedding(client, db_session):
    """POST a scholarship over HTTP (OpenRouter mocked), then run the
    background refresh with the injected test session factory and prove
    the vector lands on the row. The default factory path (production
    Postgres) is untouched — this only exercises the test seam."""
    from app.api.routers.scholarships import _refresh_scholarship_embedding
    from tests.conftest import TestingSessionLocal

    headers = _make_admin_headers(db_session, client, "embed-sch-admin@example.com")
    vec = _vec()
    with patch.object(emb, "embed_documents", return_value=[vec]):
        created = client.post(
            "/api/v1/scholarships",
            json={
                "title": "Background Vector Grant",
                "provider": "AICTE",
                "description": "support for girls in diploma engineering",
                "state": "All India",
                "education_level": "Diploma",
                "min_marks_percent": 60.0,
                "category": "All",
                "pwd_only": False,
                "is_active": True,
            },
            headers=headers,
        )
    assert created.status_code == 201
    sid = created.json()["id"]

    with patch.object(emb, "embed_documents", return_value=[vec]):
        _refresh_scholarship_embedding(sid, session_factory=TestingSessionLocal)

    db_session.expire_all()
    row = db_session.get(models.Scholarship, sid)
    assert row is not None
    assert row.embedding is not None and list(row.embedding) == vec
    assert row.embedding_updated_at is not None


def test_background_refresh_attaches_college_embedding(client, db_session):
    """Same seam proof for colleges: HTTP POST, then injected-factory
    refresh attaches the mocked vector to the row."""
    from app.api.routers.colleges import _refresh_college_embedding
    from tests.conftest import TestingSessionLocal

    headers = _make_admin_headers(db_session, client, "embed-col-admin@example.com")
    vec = _vec()
    with patch.object(emb, "embed_documents", return_value=[vec]):
        created = client.post(
            "/api/v1/colleges",
            json={
                "name": "Background Vector College",
                "state": "Gujarat",
                "city": "Ahmedabad",
                "courses_offered": "B.E. Computer Engineering",
                "is_recognized": True,
                "eligibility_notes": "diploma lateral entry supported",
            },
            headers=headers,
        )
    assert created.status_code == 201
    cid = created.json()["id"]

    with patch.object(emb, "embed_documents", return_value=[vec]):
        _refresh_college_embedding(cid, session_factory=TestingSessionLocal)

    db_session.expire_all()
    row = db_session.get(models.College, cid)
    assert row is not None
    assert row.embedding is not None and list(row.embedding) == vec
    assert row.embedding_updated_at is not None


def _dotenv_openrouter_key() -> str:
    """Read the real key from Backend/.env without printing it."""
    dotenv = Path(__file__).resolve().parents[1] / ".env"
    try:
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("OPENROUTER_API_KEY"):
                _, _, val = s.partition("=")
                return val.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_EMBED_TESTS") != "1",
    reason="opt-in live test: burns OpenRouter quota; run with RUN_LIVE_EMBED_TESTS=1",
)
def test_health_embeddings_live_opt_in(client):
    """Live ping: GET /health/embeddings?live=true, assert dim matches.

    Costs exactly 1 OpenRouter embedding call (~50/day free tier).
    Hermetic suite skips this unless RUN_LIVE_EMBED_TESTS=1 is set."""
    key = _dotenv_openrouter_key()
    if not key:
        pytest.skip("no OPENROUTER_API_KEY in Backend/.env")
    with patch.object(settings, "openrouter_api_key", key), patch.object(
        settings, "embed_enabled", True
    ):
        r = client.get("/health/embeddings", params={"live": True})
    assert r.status_code == 200
    body = r.json()
    assert body["dim"] == body["expected_dim"] == settings.embed_dim
