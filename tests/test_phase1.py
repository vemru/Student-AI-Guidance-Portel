import httpx
import openai
import types
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from app.main import app
import app.llm as llm

client = TestClient(app)


def test_parse_planner_json_valid():
    raw = '{"profile_update": {"country": "IN", "level": "ug"}, "topic": "career", "needs_fresh": true, "queries": ["ug careers india"]}'
    res = llm.parse_planner_json(raw, fallback_query="fallback")
    assert res["profile_update"] == {"country": "IN", "level": "ug"}
    assert res["topic"] == "career"
    assert res["needs_fresh"] is True
    assert res["queries"] == ["ug careers india"]


def test_parse_planner_json_fenced_markdown():
    raw = '```json\n{"profile_update": {"level": "10th"}, "topic": "admission", "needs_fresh": false, "queries": ["10th admission options"]}\n```'
    res = llm.parse_planner_json(raw, fallback_query="fallback")
    assert res["profile_update"] == {"level": "10th"}
    assert res["queries"] == ["10th admission options"]


def test_parse_planner_json_malformed():
    raw = "Here is my thought: {bad json without closing"
    res = llm.parse_planner_json(raw, fallback_query="10th science diploma india")
    assert res["profile_update"] == {}
    assert res["needs_fresh"] is True
    assert res["queries"] == ["10th science diploma india"]


def test_parse_planner_json_missing_keys():
    raw = '{"some_other_key": 123}'
    res = llm.parse_planner_json(raw, fallback_query="fallback query")
    assert res["profile_update"] == {}
    assert res["topic"] == "general"
    assert res["queries"] == ["fallback query"]


def test_chat_endpoint_mocked():
    with patch("app.llm.ask") as mock_ask:
        # First call: planner, second call: counselor answer
        mock_ask.side_effect = [
            '{"profile_update": {"level": "school"}, "topic": "general", "needs_fresh": false, "queries": ["school options"]}',
            "Hello! I can help you choose between 12th grade and diploma options.",
        ]
        resp = client.post(
            "/api/chat",
            json={
                "messages": [{"role": "user", "content": "I am in 10th standard. What should I do next?"}],
                "profile": {},
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "answer" in data
        assert data["sources"] == []
        assert data["profile_update"] == {"level": "school"}


def test_chat_endpoint_input_limits():
    # Content exceeding 2000 chars should be rejected
    long_content = "a" * 2001
    resp = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": long_content}]},
    )
    assert resp.status_code == 422

    # More than 20 messages should be rejected
    too_many = [{"role": "user", "content": f"msg {i}"} for i in range(21)]
    resp = client.post("/api/chat", json={"messages": too_many})
    assert resp.status_code == 422


@pytest.mark.parametrize("payload", [
    {"messages": [{"role": "invalid", "content": "Example"}, {"role": "user", "content": "Help"}]},
    {"messages": [{"role": "assistant", "content": "a" * 2001}, {"role": "user", "content": "Help"}]},
    {"messages": [{"role": "user", "content": "Help"}, {"role": "assistant", "content": "Reply"}]},
    {"messages": [{"role": "user", "content": "Help"}], "message": "A different question"},
    {"message": "a" * 2001},
    {"message": "  "},
])
def test_invalid_chat_input_stops_before_planning(payload):
    with patch("app.llm.plan", return_value={"skip_retrieval": True}) as plan, \
            patch("app.llm.ask", return_value="Reply"):
        response = client.post("/api/chat", json=payload)
    assert response.status_code == 422
    plan.assert_not_called()


def test_matching_message_alias_keeps_history():
    messages = [{"role": "assistant", "content": "a" * 2000}, {"role": "user", "content": "Help"}]
    with patch("app.llm.plan", return_value={"skip_retrieval": True}) as plan, \
            patch("app.llm.ask", return_value="Reply") as ask:
        response = client.post("/chat", json={"messages": messages, "message": "Help"})
    assert response.status_code == 200
    assert plan.call_args.args[0] == ask.call_args.args[0] == messages


def test_open_ended_non_engineering_query():
    # Tests that fields like nursing in Canada or culinary arts in France are parsed without constraint
    with patch("app.llm.ask") as mock_ask, \
         patch("app.retrieval.retrieve", return_value=([], True)), \
         patch("app.search.web_search", return_value=[]):
        mock_ask.side_effect = [
            '{"profile_update": {"country": "Canada", "field": "Nursing", "level": "ug"}, "topic": "admission", "needs_fresh": true, "queries": ["nursing undergraduate programs canada admission"]}',
            "Nursing programs in Canada vary by province. Check the nursing pathways at your preferred schools.",
        ]
        resp = client.post(
            "/api/chat",
            json={
                "messages": [{"role": "user", "content": "I want to study nursing in Canada. What are the pathways?"}],
                "profile": {},
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["profile_update"]["country"] == "Canada"
        assert data["profile_update"]["field"] == "Nursing"
        assert "I couldn't verify" in data["answer"]
        assert "Check the nursing pathways" in data["answer"]
        assert "vary by province" not in data["answer"]


def test_ask_raises_upstream_error_when_choices_missing():
    fake = types.SimpleNamespace(
        choices=None,
        model_extra={"error": {"message": "Rate limit exceeded: free-models-per-day", "code": 429}},
    )
    fake_client = types.SimpleNamespace(chat=types.SimpleNamespace(
        completions=types.SimpleNamespace(create=lambda **k: fake)))

    def _fallback_boom(**k):
        raise RuntimeError("fallback down")

    fb_client = types.SimpleNamespace(chat=types.SimpleNamespace(
        completions=types.SimpleNamespace(create=_fallback_boom)))
    with patch.object(llm, "get_llm_client", return_value=fake_client), \
            patch.object(llm, "get_fallback_client", return_value=fb_client):
        with pytest.raises(RuntimeError) as exc:
            llm.ask([{"role": "user", "content": "hi"}])
    assert "free-models-per-day" in str(exc.value)
    assert "NoneType" not in str(exc.value)


FB_URL = "http://fb.local/v1"


def _fake_openai(primary_effects, fb_effects=None):
    """Stands in for the OpenAI class; dispatches on base_url and records create() calls."""
    p_calls, f_calls = [], []

    def make_create(base_url, api_key, effects, calls):
        def create(**kwargs):
            calls.append({**kwargs, "base_url": base_url, "api_key": api_key})
            effect = effects.pop(0)
            if isinstance(effect, Exception):
                raise effect
            if isinstance(effect, types.SimpleNamespace) and hasattr(effect, "choices"):
                return effect  # raw completion object (empty-choices case)
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=effect))])
        return create

    def factory(base_url=None, api_key=None, max_retries=None, timeout=None):
        assert timeout is not None and timeout > 0
        if base_url == FB_URL:
            effects, calls = fb_effects, f_calls
        else:
            effects, calls = primary_effects, p_calls
        return types.SimpleNamespace(chat=types.SimpleNamespace(
            completions=types.SimpleNamespace(
                create=make_create(base_url, api_key, effects, calls))))
    return factory, p_calls, f_calls


_RATE_LIMIT = openai.RateLimitError(
    message="Rate limit exceeded: free-models-per-day",
    response=httpx.Response(429, request=httpx.Request("POST", "http://primary.local/v1")),
    body=None)
_AUTH = openai.AuthenticationError(
    message="model config rejected the key",
    response=httpx.Response(401, request=httpx.Request("POST", "http://primary.local/v1")),
    body=None)
_BAD_REQUEST = openai.BadRequestError(
    message="malformed request payload",
    response=httpx.Response(400, request=httpx.Request("POST", "http://primary.local/v1")),
    body=None)
_CONN = openai.APIConnectionError(
    request=httpx.Request("POST", "http://fb.local/v1"))
_EMPTY = types.SimpleNamespace(choices=[], model_extra={"error": {"message": "provider gave no completions"}})


def test_ask_falls_back_once_and_uses_fallback_model(capsys):
    factory, p_calls, f_calls = _fake_openai([_RATE_LIMIT], ["fallback answer"])
    with patch.object(llm, "OpenAI", factory), \
         patch.object(llm, "LLM_FALLBACK_BASE_URL", FB_URL), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", "sk-fallback-secret"), \
         patch.object(llm, "LLM_FALLBACK_MODEL", "fb-model-xyz"), \
         patch.object(llm, "LLM_API_KEY", "sk-primary-secret"):
        out = llm.ask([{"role": "user", "content": "hi"}], model="openrouter/free")

    assert out == "fallback answer"
    assert p_calls[0]["model"] == "openrouter/free"
    assert p_calls[0]["api_key"] == "sk-primary-secret"
    assert f_calls[0]["model"] == "fb-model-xyz"  # never the OpenRouter model name
    assert f_calls[0]["api_key"] == "sk-fallback-secret"
    err = capsys.readouterr().err
    assert err.count("primary LLM failed (429), using fallback") == 1


def test_ask_falls_back_when_primary_key_is_rejected(capsys):
    assert llm._is_provider_failure(_AUTH)
    factory, p_calls, f_calls = _fake_openai([_AUTH], ["fallback answer"])
    with patch.object(llm, "OpenAI", factory), \
         patch.object(llm, "LLM_FALLBACK_BASE_URL", FB_URL), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", "sk-fallback-secret"), \
         patch.object(llm, "LLM_FALLBACK_MODEL", "fb-model-xyz"):
        out = llm.ask([{"role": "user", "content": "hi"}])

    assert out == "fallback answer"
    assert len(p_calls) == 1 and len(f_calls) == 1
    assert "primary LLM failed (401), using fallback" in capsys.readouterr().err


def test_ask_surfaces_malformed_request_without_fallback(capsys):
    assert not llm._is_provider_failure(_BAD_REQUEST)
    factory, p_calls, f_calls = _fake_openai([_BAD_REQUEST], ["never reached"])
    with patch.object(llm, "OpenAI", factory), \
         patch.object(llm, "LLM_FALLBACK_BASE_URL", FB_URL), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", "sk-fallback-secret"), \
         patch.object(llm, "LLM_FALLBACK_MODEL", "fb-model-xyz"):
        with pytest.raises(openai.BadRequestError):
            llm.ask([{"role": "user", "content": "hi"}])
    assert f_calls == []
    assert "using fallback" not in capsys.readouterr().err


def test_ask_fallback_disabled_when_vars_unset(capsys):
    with patch.object(llm, "LLM_FALLBACK_BASE_URL", ""), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", ""), \
         patch.object(llm, "LLM_FALLBACK_MODEL", ""):
        assert llm.get_fallback_client() is None
    factory, p_calls, f_calls = _fake_openai([_RATE_LIMIT])
    with patch.object(llm, "OpenAI", factory), \
         patch.object(llm, "LLM_FALLBACK_BASE_URL", ""), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", ""), \
         patch.object(llm, "LLM_FALLBACK_MODEL", ""):
        with pytest.raises(openai.RateLimitError) as exc:
            llm.ask([{"role": "user", "content": "hi"}])
    assert f_calls == []
    assert "free-models-per-day" in str(exc.value)
    assert "using fallback" not in capsys.readouterr().err


def test_ask_both_fail_reports_both_upstream_texts_without_keys(capsys):
    factory, p_calls, f_calls = _fake_openai([_RATE_LIMIT], [_CONN])
    with patch.object(llm, "OpenAI", factory), \
         patch.object(llm, "LLM_FALLBACK_BASE_URL", FB_URL), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", "sk-fallback-secret"), \
         patch.object(llm, "LLM_FALLBACK_MODEL", "fb-model-xyz"), \
         patch.object(llm, "LLM_API_KEY", "sk-primary-secret"):
        with pytest.raises(RuntimeError) as exc:
            llm.ask([{"role": "user", "content": "hi"}])
    msg = str(exc.value)
    assert "free-models-per-day" in msg and "Connection error" in msg
    out = msg + capsys.readouterr().err
    assert "sk-primary-secret" not in out and "sk-fallback-secret" not in out


def test_ask_empty_choices_falls_back(capsys):
    factory, p_calls, f_calls = _fake_openai([_EMPTY], ["saved"])
    with patch.object(llm, "OpenAI", factory), \
         patch.object(llm, "LLM_FALLBACK_BASE_URL", FB_URL), \
         patch.object(llm, "LLM_FALLBACK_API_KEY", "sk-fallback-secret"), \
         patch.object(llm, "LLM_FALLBACK_MODEL", "fb-model-xyz"), \
         patch.object(llm, "LLM_API_KEY", "sk-primary-secret"):
        out = llm.ask([{"role": "user", "content": "hi"}])
    assert out == "saved"
    assert capsys.readouterr().err.count("primary LLM failed (RuntimeError), using fallback") == 1


# ---- Profile hardening ----

PLANNER_OK = '{"profile_update": {}, "topic": "general", "needs_fresh": false, "queries": []}'
ANSWER_OK = "Here are some pathways to consider."


def _post_chat(planner_json):
    with patch("app.llm.ask") as mock_ask, \
            patch("app.retrieval.retrieve") as mock_retrieve, \
            patch("app.search.web_search", return_value=[]):
        mock_ask.side_effect = [planner_json, ANSWER_OK]
        mock_retrieve.return_value = ([], False)
        resp = client.post(
            "/api/chat",
            json={"messages": [{"role": "user", "content": "I want to study nursing in Canada."}]},
        )
        assert resp.status_code == 200
        retrievals = list(mock_retrieve.call_args_list)
    return resp.json(), retrievals


def test_profile_update_merge_drops_and_trims():
    marks = "x" * 250
    planner = ('{"profile_update": {"country": "", "level": "  12th  ", "marks": "' + marks
               + '", "language": 123, "hobby": "football"}, "topic": "general", "needs_fresh": false, "queries": []}')
    data, _ = _post_chat(planner)
    assert data["profile_update"] == {"level": "12th", "marks": "x" * 200}


def test_country_name_is_normalized_for_retrieval():
    data, retrievals = _post_chat(
        '{"profile_update": {"country": "Canada"}, "topic": "admission", "needs_fresh": false, "queries": []}')
    assert data["profile_update"]["country"] == "Canada"
    assert all(c.kwargs["country"] == "CA" for c in retrievals)


def test_country_two_letter_code_filters():
    _, retrievals = _post_chat(
        '{"profile_update": {"country": "CA"}, "topic": "admission", "needs_fresh": false, "queries": []}')
    assert all(c.kwargs["country"] == "CA" for c in retrievals)


@pytest.mark.parametrize("flags", [{}, {"question_breadth": "specific", "skip_retrieval": True}])
def test_profile_keeps_country_and_state_across_turns(flags):
    plan = {**flags, "profile_update": {"country": "CA", "state": "Ontario"}}
    with patch("app.llm.plan", side_effect=[plan, {"skip_retrieval": True}]), \
            patch("app.retrieval.retrieve", return_value=([], False)), \
            patch("app.search.web_search", return_value=[]), \
            patch("app.llm.ask", return_value=ANSWER_OK):
        first = client.post("/api/chat", json={"message": "I live in Ontario, Canada."})
        second = client.post("/api/chat", json={"message": "What should I study?",
                                               "profile": first.json()["profile"]})
    for response in (first, second):
        assert response.status_code == 200
        assert response.json()["profile"]["country"] == "CA"
        assert response.json()["profile"]["state"] == "Ontario"


def test_profile_country_cap_at_200():
    from pydantic import ValidationError
    from app.models import Profile
    with pytest.raises(ValidationError):
        Profile(country="a" * 201)
    Profile(country="b" * 200)

def test_retry_503_uses_three_delays_and_stops(capsys):
    unavailable = openai.InternalServerError(
        message="high demand",
        response=httpx.Response(503, request=httpx.Request("POST", "http://primary.local/v1")),
        body=None,
    )
    with patch.object(llm, "_complete", side_effect=unavailable) as complete, \
         patch.object(llm.time, "sleep") as sleep:
        with pytest.raises(openai.InternalServerError):
            llm._complete_with_retry(None, "test", [], 0, "primary")

    assert complete.call_count == 4
    assert [call.args[0] for call in sleep.call_args_list] == [2, 5, 10]
    assert "503 on attempt 4/4" in capsys.readouterr().err


def test_specific_empty_queries_still_retrieves_instead_of_skipping():
    res = llm.parse_planner_json(
        '{"question_breadth": "specific", "topic": "general", "needs_fresh": false, '
        '"search_query": "", "market_query": ""}',
        fallback_query="IN school 10th diploma vs science",
    )
    assert not res["skip_retrieval"]
    assert res["queries"] == ["IN school 10th diploma vs science"]
