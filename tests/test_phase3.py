from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
import app.search as search
import app.sources as sources

client = TestClient(app)


def test_label_source_domains():
    assert sources.label_source("https://www.bls.gov/ooh/computer-and-information-technology/") == "OFFICIAL"
    assert sources.label_source("https://scholarships.gov.in/All-Scholarships") == "OFFICIAL"
    assert sources.label_source("https://oxford.ac.uk/admissions") == "OTHER"
    assert sources.label_source("https://gujdiploma.admissions.nic.in/admission") == "OFFICIAL"
    assert sources.label_source("https://www.reddit.com/r/cscareerquestions") == "COMMUNITY"
    assert sources.label_source("https://techblog.example.com/careers") == "OTHER"


def test_blocked_domains():
    assert sources.is_blocked("https://reddit.com/r/college") is True
    assert sources.is_blocked("https://www.reddit.com/r/all") is True
    assert sources.is_blocked("https://www.educanada.ca") is False


def test_ranking_priority():
    items = [
        {"url": "https://blog.com/1", "label": "OTHER", "date": None, "position": 1},
        {"url": "https://gov.in/1", "label": "OFFICIAL", "date": None, "position": 2},
        {"url": "https://reddit.com/1", "label": "COMMUNITY", "date": "yesterday", "position": 3},
    ]
    ranked = sources.rank_sources(items)
    assert ranked[0]["label"] == "OFFICIAL"
    assert ranked[-1]["label"] == "COMMUNITY"


def test_search_caps_and_empty(monkeypatch):
    monkeypatch.setenv("SEARCH_API_KEY", "fixture-key")
    assert search.web_search("") == []
    with patch("httpx.post") as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "organic": [
                {"title": f"T{i}", "link": f"https://www.bls.gov/{i}", "snippet": f"S{i}", "date": "2026-05-01"}
                for i in range(10)
            ]
        }
        res = search.web_search("test query", num_results=5, country="IN")
        assert mock_post.call_args.kwargs["json"]["gl"] == "in"
        assert len(res) == 10
        assert res[0]["label"] == "OFFICIAL"


def test_search_failure_falls_back_to_index():
    with patch("app.search.web_search") as mock_search, patch("app.llm.ask") as mock_ask:
        mock_search.side_effect = Exception("Search network error")
        mock_ask.return_value = "Guidance based on index [1]."

        resp = client.post(
            "/api/chat",
            json={"messages": [{"role": "user", "content": "Tell me about UK higher education options."}]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "Guidance based on index" in data["answer"]


def test_job_outlook_triggers_live_and_preserves_date():
    with patch("app.search.web_search") as mock_search, patch("app.llm.ask") as mock_ask:
        mock_search.return_value = [{
            "title": "Data Scientist Outlook 2026",
            "url": "https://pib.gov.in/outlook",
            "snippet": "Demand grows 15% with emphasis on ML.",
            "date": "4 months ago",
            "region": "IN",
            "position": 1,
            "label": "OFFICIAL",
        }]
        mock_ask.side_effect = [
            '{"question_breadth":"specific","topic":"job_outlook","needs_fresh":true,'
            '"search_query":"data science outlook","market_query":"data scientist demand"}',
            "Data science job outlook is positive with 15% demand [1].",
        ]

        resp = client.post(
            "/api/chat",
            json={"profile": {"country": "IN"}, "messages": [{"role": "user", "content": "Will I get a job if I study data science? What is the job outlook?"}]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["sources"]) == 1
        assert data["sources"][0]["date"] == "4 months ago"
        assert data["sources"][0]["label"] == "OFFICIAL"


def test_is_recent_publication_handles_sept_and_iso_dates(monkeypatch):
    from datetime import date as real_date

    class FixedDate(real_date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 25)

    monkeypatch.setattr(sources, "date", FixedDate)
    assert sources.is_recent_publication("Sept 24, 2026")
    assert sources.is_recent_publication("24 Sept 2026")
    assert sources.is_recent_publication("2026-08-27T14:30:00Z")
    assert not sources.is_recent_publication("Sept 24, 2024")
