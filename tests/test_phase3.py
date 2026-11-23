from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
import app.search as search
import app.sources as sources

client = TestClient(app)


def test_label_source_domains():
    assert sources.label_source("https://www.bls.gov/ooh/computer-and-information-technology/") == "OFFICIAL"
    assert sources.label_source("https://scholarships.gov.in/All-Scholarships") == "OFFICIAL"
    assert sources.label_source("https://oxford.ac.uk/admissions") == "OFFICIAL"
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
    monkeypatch.setenv("SEARCH_API_KEY", "test-key")
    assert search.web_search("") == []
    with patch("httpx.post") as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "organic": [
                {"title": f"T{i}", "link": f"https://example{i}.gov", "snippet": f"S{i}", "date": "2026-05-01"}
                for i in range(10)
            ]
        }
        res = search.web_search("test query", num_results=5)
        assert len(res) == 10
        assert res[0]["label"] == "OFFICIAL"


def test_search_failure_falls_back_to_index():
    url = "https://example.gov/education"
    chunk = {"id": "education", "text": "Index guidance", "similarity": 0.9,
             "metadata": {"source_url": url, "source_type": "official"}}
    with patch("app.search.web_search") as mock_search, patch("app.llm.ask") as mock_ask, \
            patch("app.llm.embed", return_value=[[0.1] * 8]), \
            patch("app.store.query_chunks", return_value=[chunk]):
        mock_search.side_effect = Exception("Search network error")
        mock_ask.return_value = "Guidance based on index [1]."

        resp = client.post(
            "/api/chat",
            json={"messages": [{"role": "user", "content": "Tell me about UK higher education options."}]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["answer"] == "Guidance based on index [1]."
        assert [source["url"] for source in data["sources"]] == [url]


def test_job_outlook_triggers_live_and_preserves_date():
    with patch("app.search.web_search") as mock_search, patch("app.llm.ask") as mock_ask, \
            patch("app.llm.embed", return_value=[]):
        mock_search.return_value = [{
            "title": "Data Scientist Outlook 2026",
            "url": "https://labour.gov/outlook",
            "snippet": "Demand grows 15% with emphasis on ML.",
            "date": "4 months ago",
            "position": 1,
            "label": "OFFICIAL",
        }]
        mock_ask.return_value = "Data science job outlook is positive with 15% demand [1]."

        resp = client.post(
            "/api/chat",
            json={"messages": [{"role": "user", "content": "Will I get a job if I study data science? What is the job outlook?"}]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["sources"]) == 1
        assert data["sources"][0]["date"] == "4 months ago"
        assert data["sources"][0]["label"] == "OFFICIAL"


def test_embedding_failure_still_uses_live_search(monkeypatch):
    monkeypatch.setattr("app.llm.plan", lambda *a: {"search_query": "study options"})
    monkeypatch.setattr("app.llm.ask", lambda *a, **k: "Guidance [1].")
    with patch("app.llm.embed", side_effect=RuntimeError("offline")), \
            patch("app.search.web_search", return_value=[
                {"title": "Options", "url": "https://example.gov/options", "label": "OFFICIAL"},
            ]) as live:
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/chat", json={"message": "Study options"})
    assert response.status_code == 200
    assert len(response.json()["sources"]) == 1
    live.assert_called_once()


def test_job_ranking_prefers_recent_dates():
    older = {"label": "OFFICIAL", "date": "3 years ago", "position": 1}
    newer = {"label": "OFFICIAL", "date": "2 months ago", "position": 2}
    assert sources.rank_sources([older, newer], prefer_recent=True) == [newer, older]
