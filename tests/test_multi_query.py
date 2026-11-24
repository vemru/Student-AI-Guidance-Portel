from app.llm import parse_planner_json


def test_planner_accepts_only_known_missing_info_and_keeps_legacy_query():
    result = parse_planner_json(
        '{"question_breadth":"broad","missing_info":["location","location",{},'
        '"unknown","interests","budget"],"search_query":"","market_query":"",'
        '"queries":["admissions guide"]}'
    )
    assert result["question_breadth"] == "broad"
    assert result["missing_info"] == ["location", "interests"]
    assert result["queries"] == ["admissions guide"]
    assert not result["skip_retrieval"]
import app.main as main
import app.search as search

CHUNK = {"id": "c1", "text": "local chunk", "similarity": 0.9,
         "metadata": {"source_type": "official", "source_url": "https://a.gov.in/x",
                      "title": "Local", "fetched_at": 0}}
DUP = {"title": "Dup", "url": "https://example.gov.in/a/", "snippet": "same", "label": "OFFICIAL", "region": "IN"}


def _run(monkeypatch, plan, chunks, search_fn, answer="Answer [1]."):
    monkeypatch.setattr(main.llm, "plan", lambda *a, **k: plan)
    monkeypatch.setattr(main.retrieval, "retrieve", lambda *a, **k: (chunks, False))
    monkeypatch.setattr(main.search, "web_search", search_fn)
    monkeypatch.setattr(main.llm, "ask", lambda *a, **k: answer)
    monkeypatch.setattr(main, "build_counselor_prompt", lambda profile, context_text="": context_text)
    req = main.ChatRequest(messages=[{"role": "user", "content": "final year electrical diploma, what next?"}],
                           profile=main.StudentProfile(country="IN"))
    return main.chat(req)


def test_planner_defaults_market_query_and_keeps_legacy_queries():
    res = parse_planner_json('{"queries": ["KCET official portal"]}')
    assert res["market_query"] == ""
    assert res["search_query"] == "KCET official portal"
    assert res["queries"] == ["KCET official portal"]


def test_planner_returns_both_queries_when_market_present():
    res = parse_planner_json('{"search_query": "TFWS official portal", '
                             '"market_query": "electrical diploma JE jobs"}')
    assert res["queries"] == ["TFWS official portal", "electrical diploma JE jobs"]
    assert res["market_query"] == "electrical diploma JE jobs"


def test_market_query_forces_live_search_with_two_strong_chunks(monkeypatch):
    plan = {"profile_update": {}, "topic": "job_outlook", "needs_fresh": True,
            "queries": ["q1", "q2"], "search_query": "q1", "market_query": "q2"}
    second = dict(CHUNK, id="c2", metadata=dict(CHUNK["metadata"], source_url="https://b.gov.in/y"))
    calls = []

    def fake_search(q, **kwargs):
        calls.append(q)
        if q == "q1":
            return [DUP]
        return [dict(DUP, url="https://example.gov.in/a"), dict(DUP, url="https://example.gov.in/b")]

    resp = _run(monkeypatch, plan, [CHUNK, second], fake_search, answer="Answer [1] and [2].")
    assert calls == ["q1", "q2"]
    urls = [s.url for s in resp.sources]
    assert urls == ["https://example.gov.in/a/", "https://example.gov.in/b"]


def test_one_search_failure_does_not_kill_the_other(monkeypatch):
    plan = {"profile_update": {}, "topic": "job_outlook", "needs_fresh": True,
            "queries": ["q1", "q2"], "search_query": "q1", "market_query": "q2"}

    def fake_search(q, **kwargs):
        if q == "q1":
            raise RuntimeError("upstream timeout")
        return [DUP]

    resp = _run(monkeypatch, plan, [], fake_search)
    assert len(resp.sources) == 1


def test_fullwidth_citation_is_normalized_before_source_filtering(monkeypatch):
    plan = {"profile_update": {}, "topic": "admission", "needs_fresh": True,
            "queries": ["q1"], "search_query": "q1", "market_query": ""}

    def fake_search(q, **kwargs):
        return [DUP]

    resp = _run(monkeypatch, plan, [], fake_search, answer="Fees are Rs 3,800 【1】 per year.")
    assert "【" not in resp.answer and "】" not in resp.answer
    assert "[1]" in resp.answer
    assert len(resp.sources) == 1


def test_one_weak_chunk_still_triggers_live_search(monkeypatch):
    plan = {"profile_update": {}, "topic": "admission", "needs_fresh": True,
            "queries": ["q1"], "search_query": "q1", "market_query": ""}
    weak = [dict(CHUNK, similarity=0.2)]
    calls = []

    def fake_search(q, **kwargs):
        calls.append(q)
        return [DUP]

    _run(monkeypatch, plan, weak, fake_search)
    assert calls == ["q1"]


def test_two_strong_chunks_skip_live_search_without_market_query(monkeypatch):
    plan = {"profile_update": {}, "topic": "admission", "needs_fresh": False,
            "queries": ["q1"], "search_query": "q1", "market_query": ""}
    second = dict(CHUNK, id="c2", metadata=dict(CHUNK["metadata"], source_url="https://b.gov.in/y"))
    calls = []

    def fake_search(q, **kwargs):
        calls.append(q)
        return [DUP]

    _run(monkeypatch, plan, [CHUNK, second], fake_search)
    assert calls == []


def test_unasked_diploma_advice_is_dropped():
    answer = "Your PCM is an asset, but a diploma after 12th is not recommended. You enter NDA via UPSC [1]."
    out = main.drop_unasked_diploma_advice(answer, "How do I enter the NDA after 12th PCM?")
    assert "diploma after 12th" not in out
    assert "You enter NDA via UPSC" in out
    asked = "What about a diploma after 12th PCM?"
    assert main.drop_unasked_diploma_advice(answer, asked) == answer


def test_live_source_tiers():
    rows = [
        {"url": "https://www.bls.gov/outlook", "label": "OTHER"},
        {"url": "https://bls.gov.example.com/outlook", "label": "OFFICIAL"},
        {"url": "https://random-careers.example/outlook", "label": "OTHER"},
        {"url": "https://reddit.com/r/careers", "label": "COMMUNITY"},
    ]
    assert main.filter_live_results(rows) == [dict(rows[0], label="OFFICIAL")]


def test_eligibility_assertions_are_softened():
    out = main.soften_eligibility(
        "PCM makes you fully eligible for all wings. You are eligible. You qualify.")
    assert "fully eligible" not in out
    assert "You are eligible" not in out
    assert "You may qualify" in out


def test_merge_results_normalizes_before_dedupe():
    assert search.normalize_url("https://Example.com/a/") == "https://example.com/a"
    assert search.normalize_url("") == ""
    merged = search.merge_results([[{"url": "https://example.com/a/"}],
                                   [{"url": "https://example.com/a"}]])
    assert len(merged) == 1
    assert search.merge_results([[{"url": ""}], [{"url": ""}]]) == []


def test_fresh_lookup_searches_even_with_strong_library_matches(monkeypatch):
    plan = {"profile_update": {}, "topic": "admission", "needs_fresh": True,
            "queries": ["official entry requirements"], "search_query": "official entry requirements",
            "market_query": "", "question_breadth": "specific"}
    first = dict(CHUNK, similarity=0.9,
                 metadata=dict(CHUNK["metadata"], source_type="library"))
    second = dict(first, id="c2",
                  metadata=dict(first["metadata"], source_url="https://b.gov.in/y"))
    calls = []

    def fake_search(query, **kwargs):
        calls.append(query)
        return [DUP]

    _run(monkeypatch, plan, [first, second], fake_search)
    assert calls == ["official entry requirements"]
