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


def test_general_advice_strips_tables():
    mock_answer = (
        "A diploma could fit if you want workshop time and a subject to focus on.\n\n"
        "| Option | Trade-off |\n|---|---|\n| Diploma | Earlier specialization |"
    )
    data = chat("what about doin diploma?", mock_answer)
    assert data["answer"] == mock_answer.split("\n\n")[0]


def test_india_query_filters_foreign():
    foreign = {"title": "Study in Canada", "url": "https://www.educanada.ca/programs",
               "snippet": "Tuition counted in CAD.", "date": "2026-05-01", "label": "OFFICIAL"}
    plan = {**PLAN, "profile_update": {"country": "IN"}}
    with patch("app.llm.plan", return_value=plan), \
         patch("app.retrieval.retrieve", return_value=([], True)), \
         patch("app.search.web_search", return_value=[foreign]), \
         patch("app.llm.ask", return_value="What subjects do you enjoy?") as ask:
        resp = client.post("/api/chat", json={"message": "What should I study in India?"})
    assert resp.status_code == 200
    assert "educanada.ca" not in ask.call_args.kwargs["system"]
    assert resp.json()["sources"] == []


def test_broad_plan_reaches_counselor_and_keeps_its_questions():
    answer = "\n".join([
        "You have time to explore the kind of schoolwork you want.",
        *["- " + " ".join(["example"] * 47)] * 3,
        "",
        "Which subjects do you look forward to?",
    ])
    # The repeated lines are separated by distinct route labels.
    answer = answer.replace("- example", "- School", 1).replace("- example", "- Vocational", 1)
    raw = ('{"question_breadth": "broad", "missing_info": ["location", "board"], '
           '"profile_update": {"level": "secondary"}, "search_query": "", "market_query": ""}')
    with patch("app.llm.ask", side_effect=[raw, answer]) as ask, \
         patch("app.retrieval.retrieve", return_value=([], False)) as retrieve, \
         patch("app.search.web_search", return_value=[]):
        resp = client.post("/api/chat", json={"message": "What should I study next after secondary school?"})
    assert resp.status_code == 200
    retrieve.assert_called_once()
    assert "secondary school" in retrieve.call_args.kwargs["query"]
    assert ask.call_count == 2
    system = ask.call_args.kwargs["system"]
    assert '"question_breadth": "broad"' in system
    assert '"missing_info": ["location", "board"]' in system
    assert resp.json()["answer"].endswith("Which subjects do you look forward to?")


def test_option_named_in_message_does_not_become_student_profile():
    raw = ('{"question_breadth": "broad", "missing_info": ["interests"], '
           '"search_query": "", "market_query": ""}')
    message = "A friend took a diploma in accounting. I have no idea what to study."
    with patch("app.llm.ask", side_effect=[raw, "What kind of work do you enjoy?"]) as ask:
        resp = client.post("/api/chat", json={"message": message})
    assert resp.status_code == 200
    planner_payload = ask.call_args_list[0].args[0][1]["content"]
    assert '"level": "Diploma"' not in planner_payload
    assert "Level: Diploma" not in ask.call_args.kwargs["system"]
    assert resp.json()["profile"]["level"] == ""
    assert resp.json()["profile"]["stream"] == ""


def test_planner_updates_reach_the_profile_panel_without_stale_aliases():
    plan = ('{"question_breadth": "broad", "search_query": "", "market_query": "", '
            '"profile_update": {"field": "Design", "country": "IN", "state": "Gujarat"}}')
    payload = {"message": "I now study design in Gujarat.",
               "profile": {"state": "Delhi", "stream": "Science", "field": "Science", "country": "Delhi"}}
    with patch("app.llm.ask", side_effect=[plan, "What would you like to explore?"]) as ask:
        resp = client.post("/api/chat", json=payload)
    assert resp.status_code == 200
    profile = resp.json()["profile"]
    assert profile["stream"] == "Design"
    assert profile["state"] == "Gujarat"
    assert "field" not in profile and "country" not in profile
    assert "Stream: Science" not in ask.call_args.kwargs["system"]


def test_broad_answer_keeps_relevant_diploma_option():
    raw = '{"question_breadth": "broad", "search_query": "", "market_query": ""}'
    answer = "A diploma after 12th could suit you if you want workshop practice. Availability varies."
    with patch("app.llm.ask", side_effect=[raw, answer]):
        resp = client.post("/api/chat", json={"message": "What could I do after 12th?"})
    assert resp.json()["answer"] == answer


def test_invalid_planner_does_not_search_or_guess_profile():
    message = "A friend took a diploma. I might hurt myself tonight. Should I change courses?"
    answer = "Please reach out to a trusted person nearby now."
    with patch("app.llm.ask", side_effect=["malformed", "still malformed", answer]) as ask, \
         patch("app.retrieval.retrieve") as retrieve, patch("app.search.web_search") as search:
        resp = client.post("/api/chat", json={"message": message})
    assert resp.status_code == 200
    assert ask.call_count == 3
    assert resp.json()["profile"]["level"] == ""
    retrieve.assert_not_called()
    search.assert_not_called()


def test_guard_helpers_classify():
    assert main.is_general_advice("what about doin diploma?")
    assert main.is_general_advice("should I do engineering?")
    assert not main.is_general_advice("what are the fees?")
    assert not main.is_general_advice("compare fees for JNTUH and OU")
    stripped = main.strip_tables("Intro\n\n| A | B |\n|---|---|\n| 1 | 2 |")
    assert "Intro" in stripped and "|" not in stripped


def test_prompt_has_new_counselor_rules():
    text = prompts.COUNSELOR_SYSTEM_PROMPT.lower()
    assert "verdict-first" not in text
    assert "[n]" not in text
    for rule in ("factual trade-off", "cite each with its source number", "location and board",
                 "at most two questions", "based on what you told me", "pause all career advice",
                 "numbered source such as [1] or [2]"):
        assert rule in text


def test_fullwidth_markers_are_normalized():
    assert main.align_inline_citations("see 【1】", {1: 1}) == "see [1]"
    assert main.align_inline_citations("see 【9】", {1: 1}) == "see "
    assert main.align_inline_citations("Claim 【n】 and evidence [2].", {2: 1}) == "Claim and evidence [1]."


def test_comma_markers_resolve_to_multiple_sources():
    assert main.align_inline_citations("see [1, 3]", {1: 1, 3: 2}) == "see [1, 2]"


def test_matching_number_does_not_supply_a_missing_citation():
    source = {"title": "Application guide", "url": "https://example.gov/guide",
              "snippet": "Application opened in 2026.", "label": "OFFICIAL"}
    data = chat("What is the tuition fee?", "The fee is 2026.", search_results=[source])
    assert data["sources"] == []
    assert "[1]" not in data["answer"]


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


def test_strong_library_match_skips_live_search(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8])
    monkeypatch.setattr(retrieval.store, "query_chunks", lambda *a, **k: [
        {"id": "l", "text": "library", "similarity": 0.7,
         "metadata": {"source_url": "https://y.gov.in/l", "source_type": "library", "fetched_at": 0}},
    ])
    _, needs_live = retrieval.retrieve("polytechnic fees", topic="finance", planner_needs_fresh=True)
    assert not needs_live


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


def test_source_region_gate(monkeypatch):
    chunks = [
        {"id": code, "text": f"{code} source body", "similarity": 0.9,
         "metadata": {"country": code, "source_url": url, "title": code}}
        for code, url in (("US", "https://bls.gov/"), ("IN", "https://example.gov.in/"))
    ]
    cases = [
        ({}, "", None, []),
        ({"country": "US"}, "IN", "US", ["US"]),
        ({}, "IN", "IN", ["IN"]),
        ({"country": "Unknown place"}, "IN", None, []),
    ]
    for profile, default, country, regions in cases:
        monkeypatch.setenv("DEFAULT_COUNTRY", default)
        plan = {"question_breadth": "broad", "search_query": "education options"}
        with patch("app.llm.plan", return_value=plan), \
             patch("app.retrieval.retrieve", return_value=(chunks, True)) as retrieve, \
             patch("app.search.web_search", return_value=[]) as search, \
             patch("app.llm.ask", return_value="Example [1].") as ask:
            resp = client.post("/api/chat", json={"message": "What can I study?", "profile": profile})
        assert resp.status_code == 200
        assert retrieve.call_args.kwargs["country"] == country
        assert search.call_args.kwargs.get("country") == country
        assert [source["region"] for source in resp.json()["sources"]] == regions
        prompt = ask.call_args.kwargs["system"]
        for code in ("US", "IN"):
            assert (f"{code} source body" in prompt) == (code in regions)
            assert (f"region {code}," in prompt) == (code in regions)
        if not regions:
            assert "[1]" not in resp.json()["answer"]
