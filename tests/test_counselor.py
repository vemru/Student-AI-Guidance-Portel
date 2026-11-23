from unittest.mock import patch

import app.main as main
import app.prompts as prompts
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

PLAN = {"profile_update": {}, "topic": "general", "needs_fresh": False, "queries": ["options"]}


def chat(message, answer, search_results=None, history=None):
    effects = answer if isinstance(answer, list) else [answer]
    with patch("app.llm.plan", return_value=PLAN), \
         patch("app.llm.ask", side_effect=effects), \
         patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=[]), \
         patch("app.search.web_search", return_value=search_results or []):
        resp = client.post("/api/chat", json={
            "messages": [*(history or []), {"role": "user", "content": message}],
            "profile": {}})
    assert resp.status_code == 200
    return resp.json()


def test_diploma_advice_is_verdict_first_without_table():
    mock_answer = (
        "Verdict: generally NOT recommended — a diploma after 12th PCM is largely redundant.\n\n"
        "The trade-off: it delays your B.Tech by a year.\n\n"
        "| Option | Trade-off |\n|---|---|\n| 3-year diploma | blocks NDA direct entry [1] |\n"
        "| Direct B.Tech | faster, keeps NDA open [2] |"
    )
    data = chat("what about doin diploma?", mock_answer)
    answer = data["answer"].lower()
    assert "verdict" in answer or "trade-off" in answer or "redundant" in answer
    assert "|" not in data["answer"]
    assert "|---" not in data["answer"]


def test_india_query_filters_foreign():
    mock_answer = (
        "Verdict: after 12th science, engineering is a solid path.\n\n"
        "An option students hear about: moving to Canada — fees around CAD 20k [1].\n\n"
        "Next step: check your JEE preparation [2]."
    )
    foreign = {"title": "Study in Canada", "url": "https://www.educanada.ca/programs",
               "snippet": "Tuition counted in CAD.", "date": "2026-05-01", "label": "OFFICIAL"}
    data = chat("what should i do after 12th science in India?", mock_answer, search_results=[foreign])
    blob = str(data)
    assert "canada" not in blob.lower()
    assert "cad" not in blob.lower()
    assert data["sources"] == []


def test_sparse_profile_gets_diagnostic_questions():
    data = chat("should I do engineering?", "Engineering is a broad field with many branches.")
    assert data["answer"].strip().endswith("?")
    assert "marks" in data["answer"].lower()
    assert "stream" in data["answer"].lower()


def test_guard_helpers_classify():
    assert main.is_general_advice("what about doin diploma?")
    assert main.is_general_advice("should I do engineering?")
    assert not main.is_general_advice("what are the fees?")
    assert not main.is_general_advice("compare fees for JNTUH and OU")
    stripped = main.strip_tables("Intro\n\n| A | B |\n|---|---|\n| 1 | 2 |")
    assert "Intro" in stripped and "|" not in stripped
    assert main.is_foreign_result({"url": "https://www.studyincanada.ca/x", "title": "t", "snippet": "s"})
    assert main.is_foreign_result({"url": "https://jee.nic.in/x", "title": "Canada guide", "snippet": "s"})
    assert not main.is_foreign_result({"url": "https://jee.nic.in/x", "title": "JEE Main 2026", "snippet": "official"})


def test_prompt_has_new_counselor_rules():
    text = prompts.COUNSELOR_SYSTEM_PROMPT
    for rule in ("Verdict-First", "Diagnose Before Prescribing", "diagnostic questions",
                 "No Tables for General Advice", "Context Relevance Filter", "Challenge Bad Plans",
                 "one short line of validation", "at most one open follow-up question",
                 "leave the final decision to the student",
                 "as the sources name them", "dated [n] citation",
                 "assumed benefit uncritically", "Quote fee and income figures",
                 "official authority", "Exam-Disambiguation", "Planner Prompting", "Number-Defensive",
                 "Verified-library (VERIFIED) entries outrank"):
        assert rule in text


def test_fullwidth_markers_are_normalized():
    assert main.align_inline_citations("see 【1】", {1: 1}) == "see [1]"
    assert main.align_inline_citations("see 【9】", {1: 1}) == "see "


def test_comma_markers_resolve_to_multiple_sources():
    assert main.align_inline_citations("see [1, 3]", {1: 1, 3: 2}) == "see [1, 2]"


def test_matching_number_does_not_create_a_citation():
    source = {"title": "Applications", "url": "https://example.gov/apply",
              "snippet": "Applications open in 2026.", "label": "OFFICIAL"}
    result = chat("What are the fees?", "Tuition is 2026 dollars.", [source])
    assert result["sources"] == []
    assert "[1]" not in result["answer"]


def test_retrieve_puts_library_first(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8])
    monkeypatch.setattr(retrieval.store, "query_chunks", lambda *a, **k: [
        {"id": "o", "text": "official", "similarity": 0.9,
         "metadata": {"source_url": "https://x.gov.in/o", "source_type": "official", "fetched_at": 0}},
        {"id": "l", "text": "library", "similarity": 0.7,
         "metadata": {"source_url": "https://y.gov.in/l", "source_type": "library", "fetched_at": 0}},
    ])
    selected, _ = retrieval.retrieve("fees", rerank=True)
    assert selected[0]["metadata"]["source_type"] == "library"


def test_off_topic_library_chunk_is_dropped(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8])
    monkeypatch.setattr(retrieval.store, "query_chunks", lambda *a, **k: [
        {"id": "l", "text": "unrelated", "similarity": 0.3,
         "metadata": {"source_url": "https://y.gov.in/l", "source_type": "library", "fetched_at": 0}},
        {"id": "o", "text": "official", "similarity": 0.9,
         "metadata": {"source_url": "https://x.gov.in/o", "source_type": "official", "fetched_at": 0}},
    ])
    selected, _ = retrieval.retrieve("fees")
    assert [c["id"] for c in selected] == ["o"]


def test_freshness_request_takes_precedence_over_library(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8])
    monkeypatch.setattr(retrieval.store, "query_chunks", lambda *a, **k: [
        {"id": "l", "text": "library", "similarity": 0.7,
         "metadata": {"source_url": "https://y.gov.in/l", "source_type": "library", "fetched_at": 0}},
    ])
    _, needs_live = retrieval.retrieve("polytechnic fees", topic="finance", planner_needs_fresh=True)
    assert needs_live


def test_alt_query_surfaces_library_fact(monkeypatch):
    import app.retrieval as retrieval
    calls = {"n": 0}

    def fake_query(vec, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return [{"id": "o", "text": "official", "similarity": 0.9,
                     "metadata": {"source_url": "https://x.gov.in/o", "source_type": "official", "fetched_at": 0}}]
        return [{"id": "l", "text": "library", "similarity": 0.7,
                 "metadata": {"source_url": "https://y.gov.in/l", "source_type": "library", "fetched_at": 0}}]

    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    monkeypatch.setattr(retrieval.store, "query_chunks", fake_query)
    selected, _ = retrieval.retrieve("planner query", alt_query="raw user question")
    assert selected[0]["metadata"]["source_type"] == "library"


def test_verified_library_is_official_and_complete():
    import yaml
    entries = yaml.safe_load(open("config/verified_facts.yaml", encoding="utf-8"))
    assert len(entries) >= 10
    for e in entries:
        assert e["id"] and e["text"] and e["url"].startswith("https://")
        assert e["country"] == "IN" and e["checked"]
        assert len(e["text"]) > 60


def test_ingest_library_marks_chunks_verified(monkeypatch):
    import ingest
    seen = {}
    monkeypatch.setattr(ingest.store, "delete_library_chunks", lambda: seen.setdefault("cleared", True))
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    monkeypatch.setattr(ingest.store, "upsert_chunks",
                        lambda ids, docs, embs, metas: seen.setdefault("metas", metas))
    assert ingest.ingest_library(ingest.load_library()) >= 10
    assert seen["cleared"]
    assert seen["metas"][0].get("source_type") == "library"
    assert seen["metas"][0].get("source_url", "").startswith("https://")


def test_library_chunks_precede_live_snippets():
    import app.retrieval as retrieval
    chunks = [{"text": "verified fact body", "metadata": {
        "source_type": "library", "source_url": "https://upsc.gov.in/x", "title": "Fact"}}]
    live = [{"url": "https://example.com/b", "title": "Snippet", "snippet": "s", "label": "OTHER"}]
    ctx, sources = retrieval.build_numbered_context(chunks, live_results=live, max_sources=6)
    assert sources[0]["label"] == "VERIFIED"
    assert "verified fact body" in ctx


def test_needs_live_true_on_dynamic_topic(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8])
    monkeypatch.setattr(retrieval.store, "query_chunks", lambda *a, **k: [])
    _, needs_live = retrieval.retrieve("polytechnic fees", topic="admission")
    assert needs_live


T1_OPENING = ("Verdict: straight after 12th PCM a diploma is generally the weaker move, "
              "a direct B.Tech keeps NDA and lateral entry doors open.")

T1 = T1_OPENING + "\n\n" + (
    "Trade-offs: a three-year diploma adds a lateral-entry step and delays your B.Tech by a year.\n"
    "Per-year fees look lower, but the longer study path often makes the direct degree route cheaper overall.")


def _long_tail():
    head = ("A bachelor's degree straight after 12th PCM is generally the stronger long-term choice, "
            "so yes, prefer the degree unless money forces a shorter route. A diploma mainly buys an "
            "early job, not a lighter degree; lateral entry still lands you in second year. ")
    filler = ("Another point about degree planning and diploma fees follows here in more plain words. ")
    return head + filler * 18 + "So, want me to compare two concrete degree options for your marks and budget?"


def test_anti_repetition_and_brevity():
    first = chat("What should I do after 12th?", T1)
    history = [{"role": "user", "content": "What should I do after 12th?"},
               {"role": "assistant", "content": first["answer"]}]
    second = chat("Why diploma? Can't I do bachelors instead?",
                  T1_OPENING + "\n\n" + _long_tail(), history=history)
    answer = second["answer"]
    assert len(answer.split()) <= 150          # brevity cap held on the follow-up
    assert len(answer.split()) > 50            # reply was not emptied by the trim
    assert " ".join(answer.split()[:8]) != " ".join(first["answer"].split()[:8])
    leading = " ".join(answer.split()[:30]).lower()
    assert "bachelor" in leading or "degree" in leading
