from unittest.mock import Mock, patch
from datetime import date
import pytest

import app.main as main
import app.prompts as prompts
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

PLAN = {"profile_update": {}, "topic": "general", "needs_fresh": False, "queries": ["options"]}


@pytest.mark.parametrize(("question", "language", "reply"), [
    ("Should I pay this agent for a guaranteed seat?", "English", "Keep your payment details private."),
    ("क्या मुझे बीकॉम करना चाहिए?", "Hindi", "अपने लक्ष्य के हिसाब से विकल्प देखें।"),
    ("મારે કયો અભ્યાસક્રમ પસંદ કરવો જોઈએ?", "Gujarati", "તમારા લક્ષ્ય પ્રમાણે વિકલ્પ જુઓ."),
    ("Mujhe B.Com karna chahiye ya CA ki preparation karun?", "Hinglish", "Dono options ka schedule compare karo."),
])
def test_chat_uses_question_language_over_profile_and_sources(monkeypatch, question, language, reply):
    monkeypatch.setattr(main.llm, "plan", lambda *args: PLAN)
    monkeypatch.setattr(main.retrieval, "retrieve", lambda **kwargs: ([], True))
    monkeypatch.setattr(main.search, "web_search", lambda *args, **kwargs: [
        {"title": "입학 안내", "snippet": "입학에 필요한 서류를 확인하세요.", "url": "https://example.gov/admissions", "region": "GLOBAL"}
    ])

    def answer(messages, *, system, temperature):
        assert f"Reply in {language}." in system
        assert "입학에 필요한 서류를 확인하세요." in system
        return f"Support: {reply}"

    monkeypatch.setattr(main.llm, "ask", answer)
    response = client.post("/api/chat", json={"message": question, "profile": {"language": "Korean"}})
    assert response.status_code == 200
    assert response.json()["answer"] == reply


def test_localized_reply_keeps_guidance_and_drops_uncited_study_time():
    answer = main.format_counselor_answer(
        "Fact: सीए की तैयारी में अधिक समय लगता है।\nSupport: दोनों विकल्पों का समय-सारिणी देखकर तुलना करें।",
        0, requires_evidence=True, localized=True,
    )
    assert answer == "दोनों विकल्पों का समय-सारिणी देखकर तुलना करें।"


def test_localized_reply_places_warm_opening_first_and_limits_questions():
    answer = main.format_counselor_answer(
        "Ask: आपकी प्राथमिकता क्या है?\nFact: यह कार्यक्रम आठ सेमेस्टर का है [1]\n"
        "Warm: दोनों विकल्प समझकर निर्णय लेना समझदारी है।\n"
        "Unverified: मैं दूसरे कार्यक्रम की अवधि की पुष्टि नहीं कर सका।\n"
        "Ask: आप कितना समय दे सकते हैं?\nAsk: तीसरा प्रश्न?",
        1, localized=True,
    )
    assert answer.startswith("दोनों विकल्प समझकर निर्णय लेना समझदारी है।\n\nयह कार्यक्रम")
    assert "मैं दूसरे कार्यक्रम की अवधि की पुष्टि नहीं कर सका।" in answer
    assert answer.count("?") == 2 and "तीसरा प्रश्न" not in answer


def test_scam_contact_must_appear_in_cited_official_evidence():
    sources = [{"label": "OFFICIAL", "passage": "Call 1234 or report at example.gov."}]
    assert main._supported_scam_contacts("Fact: Call 1234 or report at example.gov [1].", sources)
    assert not main._supported_scam_contacts("Support: Call 1234.", sources)
    assert not main._supported_scam_contacts("Fact: Call 5678 [1].", sources)


def test_reply_removes_tracking_from_inline_links_and_sources(monkeypatch):
    url = "https://example.gov/admissions?id=7&utm_source=mail&oai_link_source=chat#requirements"
    phone = "[Call](tel:+9112345?oai_link_source=chat)"
    monkeypatch.setattr(main.retrieval, "build_numbered_context", lambda *args, **kwargs: (
        "Evidence", [{"id": "s1", "title": "Admissions guide", "url": url}],
    ))
    result = chat("Where is the admissions guide?", f"Open the guide at {url} [1]. {phone}")
    clean = "https://example.gov/admissions?id=7#requirements"
    assert clean in result["answer"] and "[Call](tel:+9112345)" in result["answer"]
    assert result["sources"][0]["url"] == clean
    assert "oai_link_source" not in str(result) and "utm_source" not in str(result)


def test_scam_advice_has_no_generic_verification_note(monkeypatch):
    monkeypatch.setattr(main.llm, "plan", lambda *args: {**PLAN, "topic": "admission_scam"})
    monkeypatch.setattr(main.retrieval, "retrieve", lambda **kwargs: ([], False))
    monkeypatch.setattr(main.search, "web_search", lambda *args, **kwargs: [])
    monkeypatch.setattr(main.llm, "ask", lambda *args, **kwargs:
                        "Support: Do not pay the agent.\nUnverified: the requested details from the available sources.")
    result = client.post("/api/chat", json={"message": "Should I pay this agent?", "profile": {"country": "IN"}})
    assert result.json()["answer"] == "Do not pay the agent."


def test_route_fact_requires_matching_passage_and_duration():
    sources = [{"passage": "Bachelor of Commerce lasts four years at this university."}]
    assert main._route_answer(
        "Fact: इस विश्वविद्यालय में B.Com 4 साल का है [1] || Bachelor of Commerce lasts four years",
        sources,
    ) == ""
    assert main._route_answer(
        "Fact: इस विश्वविद्यालय में B.Com चार साल का है [1] || Bachelor of Commerce lasts four years",
        sources,
    ) == "Fact: इस विश्वविद्यालय में B.Com चार साल का है [1]"
    assert main._route_answer("Fact: B.Com takes four years [1] || An unrelated quote.", sources) == ""
    assert main._route_answer("Support: Everyone can combine both routes.", sources) == ""
    assert main._route_answer(
        "Fact: Bachelor of Commerce lasts four years [1] || Bachelor of Commerce lasts four years",
        sources, "DEVANAGARI",
    ) == ""


def test_prompts_keep_distress_and_scam_guidance_distinct():
    prompt = prompts.COUNSELOR_SYSTEM_PROMPT
    assert "do not repeat their words" in prompt
    assert "End with a gentle invitation to keep talking" in prompt
    assert "You were right to check before paying" in prompt
    assert "Mention the reporting helpline only once" in prompt


def test_final_citation_check_follows_planner_hints():
    plan = {**PLAN, "question_breadth": "broad", "missing_info": ["budget"]}
    with patch("app.llm.plan", return_value=plan), \
         patch("app.retrieval.retrieve", return_value=([], True)), \
         patch("app.search.web_search", return_value=[]), \
         patch("app.llm.ask", return_value="Check admission requirements with the institution.") as ask:
        response = client.post("/api/chat", json={"message": "Help me compare two study options."})
    assert response.status_code == 200
    hints, check = ask.call_args.kwargs["system"].rsplit("Final citation check:", 1)
    assert "Planner notes (tentative)" in hints
    assert "each factual sentence" in check
    assert "question to verify" in check


def test_structured_reply_omits_unverified_facts_and_keeps_useful_steps():
    answer = ("Fact: The official guide lists an entry requirement [2].\n"
              "Fact: An unsupported programme duration.\n"
              "Fact: A claim with an unavailable source [3].\n"
              "Check: whether that requirement applies to your qualification.\n"
              "Try: comparing the weekly schedules.\n"
              "Ask: Which option is easier for you to try this week?\n"
              "An unmarked external assertion.")
    result = main.format_counselor_answer(answer, source_count=2)
    assert "The official guide lists an entry requirement [2]." in result
    assert "Check whether that requirement applies to your qualification." in result
    assert "Try comparing the weekly schedules." in result
    assert "Which option is easier for you to try this week?" in result
    assert "I couldn't verify" in result
    assert "duration" not in result and "[3]" not in result and "external assertion" not in result


def test_structured_reply_renders_full_actions_without_repeating_the_label():
    answer = ("Unverified: I couldn't verify the entry rules.\n"
              "Unverified: Whether the programme offers evening classes.\n"
              "Check: Review the official guide.\n"
              "Try: Please compare the two schedules.\n"
              "Check: You can also consult the admissions office.\n"
              "Try: Step away for a few minutes.")
    result = main.format_counselor_answer(answer, source_count=0)
    assert result.split("\n\n") == ["I couldn't verify the entry rules.",
                                          "I couldn't verify whether the programme offers evening classes.",
                                          "Review the official guide.", "Compare the two schedules.",
                                          "Consult the admissions office.", "Step away for a few minutes."]


def test_distress_reply_keeps_empathy_when_model_mixes_labeled_and_plain_lines():
    plan = {"topic": "distress", "skip_retrieval": True}
    answer = "That sounds painful after the effort you put in.\nAsk: Who can you talk to right now?"
    with patch("app.llm.plan", return_value=plan), patch("app.llm.ask", return_value=answer):
        response = client.post("/api/chat", json={"message": "I feel overwhelmed after failing an exam."})
    assert response.status_code == 200
    assert response.json()["answer"] == ("That sounds painful after the effort you put in.\n\n"
                                         "Who can you talk to right now?")


def test_structured_factual_reply_without_evidence_states_uncertainty():
    result = main.format_counselor_answer("Check: Review the admissions guide.", source_count=1,
                                          requires_evidence=True)
    assert "I couldn't verify" in result
    assert "Review the admissions guide." in result


def test_factual_reply_cannot_bypass_validation_by_omitting_labels():
    result = main.format_counselor_answer(
        "An uncited assertion. The official guide lists a criterion [1].\n"
        "Another claim cites an unavailable source [2].",
        source_count=1, requires_evidence=True)
    assert "The official guide lists a criterion [1]." in result
    assert "uncited assertion" not in result and "unavailable source" not in result


def test_labeled_support_precedes_uncertainty_and_records_cannot_smuggle_sentences():
    result = main.format_counselor_answer(
        "Support: That sounds like a lot to carry.\n"
        "Fact: First unsupported assertion. Then a cited fact [1].\n"
        "Fact: [1].\nCheck: Review the guide. This rule has changed.",
        source_count=1, requires_evidence=True)
    assert result.startswith("That sounds like a lot to carry.\n\nI couldn't verify")
    assert "unsupported assertion" not in result and "changed" not in result and "[1]" not in result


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
    assert profile["country"] == "IN"
    assert "field" not in profile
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


def test_fresh_query_searches_even_with_a_strong_library_match(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8])
    monkeypatch.setattr(retrieval.store, "query_chunks", lambda *a, **k: [
        {"id": "l", "text": "library", "similarity": 0.7,
         "metadata": {"source_url": "https://y.gov.in/l", "source_type": "library", "fetched_at": 0}},
    ])
    _, needs_live = retrieval.retrieve("polytechnic fees", topic="finance", planner_needs_fresh=True)
    assert needs_live


def test_chat_uses_live_search_when_embeddings_fail():
    from openai import APIConnectionError
    import httpx

    failure = APIConnectionError(request=httpx.Request('POST', 'http://localhost/v1/embeddings'))
    source = {"title": "Application guide", "url": "https://www.canada.ca/guide", "snippet": "Official guidance"}
    with patch("app.llm.plan", return_value=PLAN), \
         patch("app.llm.embed", side_effect=failure), \
         patch("app.search.web_search", return_value=[source]) as search, \
         patch("app.llm.ask", return_value="Check the guide [1]."):
        response = client.post("/api/chat", json={"message": "Can I apply?", "profile": {"country": "CA"}})
    assert response.status_code == 200
    search.assert_called_once()
    assert response.json()["sources"][0]["url"] == source["url"]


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
    collection = Mock()
    collection.get.return_value = {"ids": ["lib_obsolete"]}
    collection.count.return_value = 1
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    monkeypatch.setattr(ingest.store, "get_collection", lambda: collection)
    assert ingest.ingest_library(ingest.load_library()) >= 10
    metas = collection.upsert.call_args.kwargs["metadatas"]
    assert metas[0]["source_type"] == "library"
    assert metas[0]["source_url"].startswith("https://")
    collection.delete.assert_called_once_with(ids=["lib_obsolete"])


def test_library_chunks_precede_live_snippets():
    import app.retrieval as retrieval
    chunks = [{"text": "verified fact body", "metadata": {
        "source_type": "library", "source_url": "https://upsc.gov.in/x", "title": "Fact",
        "verified_on": date.today().isoformat()}}]
    live = [{"url": "https://example.com/b", "title": "Snippet", "snippet": "s", "label": "OTHER"}]
    ctx, sources = retrieval.build_numbered_context(chunks, live_results=live, max_sources=6)
    assert sources[0]["label"] == "VERIFIED"
    assert "verified fact body" in ctx


def test_fresh_context_prefers_live_version_of_verified_url():
    import app.retrieval as retrieval
    url = "https://www.canada.ca/guide"
    chunks = [{"text": "previous guidance", "metadata": {"source_type": "library",
               "source_url": url, "verified_on": date.today().isoformat()}}]
    live = [{"url": url, "title": "Current guide", "snippet": "current guidance", "label": "OFFICIAL"}]
    ctx, sources = retrieval.build_numbered_context(chunks, live_results=live, prefer_live=True)
    assert "current guidance" in ctx and "previous guidance" not in ctx
    assert sources[0]["date"] == "publication date unknown"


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
        ({}, "IN", None, []),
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


def test_chat_searches_destination_without_changing_home_country():
    raw_plan = """{
        "profile_update": {},
        "question_breadth": "specific",
        "search_country": "AU",
        "search_query": "Australia official electrical apprenticeship requirements",
        "market_query": "",
        "needs_fresh": true
    }"""
    plan = main.llm.parse_planner_json(raw_plan)
    results = [
        {"url": "https://example.gov.au/apprenticeships", "snippet": "Destination evidence"},
        {"url": "https://example.gov.uk/apprenticeships", "snippet": "Home evidence"},
    ]
    with patch("app.llm.plan", return_value=plan), \
         patch("app.retrieval.retrieve", return_value=([], True)) as retrieve, \
         patch("app.search.web_search", return_value=results) as search, \
         patch("app.llm.ask", return_value="Fact: Example [1].") as ask:
        resp = client.post("/api/chat", json={
            "message": "I live in the UK. How do I apply for an electrical apprenticeship in Australia?",
            "profile": {"country": "GB"},
        })

    assert resp.status_code == 200
    assert retrieve.call_args.kwargs["country"] == search.call_args.kwargs["country"] == "AU"
    assert resp.json()["profile"]["country"] == "GB"
    assert [source["region"] for source in resp.json()["sources"]] == ["AU"]
    prompt = ask.call_args.kwargs["system"]
    assert "Destination evidence" in prompt
    assert "Home evidence" not in prompt


def test_specific_question_still_passes_alt_query_for_library_recall():
    plan = {"question_breadth": "specific", "search_query": "gujarat polytechnic admission", "needs_fresh": False}
    with patch("app.llm.plan", return_value=plan), \
         patch("app.retrieval.retrieve", return_value=([], False)) as retrieve, \
         patch("app.search.web_search", return_value=[]), \
         patch("app.llm.ask", return_value="Check ACPC for details."):
        resp = client.post("/api/chat", json={"message": "Should I take 11th science or diploma?"})
    assert resp.status_code == 200
    assert retrieve.call_args.kwargs["alt_query"] == "Should I take 11th science or diploma?"


def test_unverified_line_strips_could_not_confirm_without_double_prefix():
    out = main.format_counselor_answer(
        "Unverified: I could not confirm how long this takes, so check the ICAI website.",
        source_count=1,
    )
    assert out == "I couldn't verify how long this takes, so check the ICAI website."


def test_soften_eligibility_catches_future_and_conditional_claims():
    assert "will be eligible" not in main.soften_eligibility("You will be eligible once results arrive.")
    assert "would be eligible" not in main.soften_eligibility("You would be eligible for Foundation.")


def test_final_citation_check_reinforces_attribution_and_scam_support_labels():
    check = prompts.FINAL_CITATION_CHECK
    assert "third person" in check.lower() or "attribute" in check.lower()
    assert "I don't have this information" in check
    assert "Support:" in check and "OTP" in check
