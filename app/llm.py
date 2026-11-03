import json
import os
import re
import sys
from dotenv import load_dotenv
from openai import APIConnectionError, OpenAI

load_dotenv()

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "openrouter/free")
PLANNER_MODEL = os.getenv("PLANNER_MODEL") or LLM_MODEL
# Optional second_provider; all three set enables one fallback retry in ask().
LLM_FALLBACK_BASE_URL = os.getenv("LLM_FALLBACK_BASE_URL", "")
LLM_FALLBACK_API_KEY = os.getenv("LLM_FALLBACK_API_KEY", "")
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "")

EMBED_BASE_URL = os.getenv("EMBED_BASE_URL", "http://localhost:11434/v1")
EMBED_API_KEY = os.getenv("EMBED_API_KEY", "ollama")
EMBED_MODEL = os.getenv("EMBED_MODEL", "embeddinggemma:300m")


def get_llm_client() -> OpenAI:
    return OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY or "dummy")


def get_embed_client() -> OpenAI:
    return OpenAI(base_url=EMBED_BASE_URL, api_key=EMBED_API_KEY or "dummy")


def get_fallback_client() -> OpenAI | None:
    if not (LLM_FALLBACK_BASE_URL and LLM_FALLBACK_API_KEY and LLM_FALLBACK_MODEL):
        return None
    return OpenAI(base_url=LLM_FALLBACK_BASE_URL, api_key=LLM_FALLBACK_API_KEY)


def _complete(client: OpenAI, model_name: str, payload: list, temperature: float) -> str:
    resp = client.chat.completions.create(
        model=model_name, messages=payload, temperature=temperature)
    if not getattr(resp, "choices", None):
        err = (getattr(resp, "model_extra", {}) or {}).get("error") or resp
        raise RuntimeError(f"upstream refusal for {model_name}: {err}")
    return resp.choices[0].message.content or ""


def _is_provider_failure(exc: BaseException) -> bool:
    """HTTP 402/429/5xx, timeouts, connection errors, empty-choice refusals.

    Other 4xx (400/401/403/404) are configuration errors and must surface.
    """
    if isinstance(exc, APIConnectionError):
        return True
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code in (402, 429) or code >= 500
    return isinstance(exc, RuntimeError)


def ask(messages: list[dict], model: str | None = None, system: str | None = None, temperature: float = 0.5) -> str:
    payload = []
    if system:
        payload.append({"role": "system", "content": system})
    payload.extend(messages)
    try:
        return _complete(get_llm_client(), model or LLM_MODEL, payload, temperature)
    except Exception as primary:
        fb_client = get_fallback_client()
        if not _is_provider_failure(primary) or fb_client is None:
            raise
        code = getattr(primary, "status_code", None)
        label = str(code) if isinstance(code, int) else type(primary).__name__
        print(f"primary LLM failed ({label}), using fallback", file=sys.stderr)
        try:
            return _complete(fb_client, LLM_FALLBACK_MODEL, payload, temperature)
        except Exception as fb:
            raise RuntimeError(f"primary failed ({primary}); fallback failed ({fb})") from fb


def clean_json_str(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    return match.group(0) if match else cleaned


def parse_planner_json(raw: str, fallback_query: str = "") -> dict:
    try:
        data = json.loads(clean_json_str(raw))
        if isinstance(data, dict):
            profile_update = data.get("profile_update")
            if not isinstance(profile_update, dict):
                profile_update = {}
            queries = data.get("queries")
            if not isinstance(queries, list) or not queries:
                queries = [fallback_query.strip()] if fallback_query.strip() else []
            return {
                "profile_update": profile_update,
                "topic": data.get("topic", "general"),
                "needs_fresh": bool(data.get("needs_fresh", False)),
                "queries": queries[:3],
            }
    except Exception:
        pass

    return {
        "profile_update": {},
        "topic": "general",
        "needs_fresh": True,
        "queries": [fallback_query.strip()] if fallback_query.strip() else [],
    }


def plan(messages: list[dict], profile: dict | None, system_prompt: str) -> dict:
    user_msgs = [m for m in messages if m.get("role") == "user"]
    last_text = user_msgs[-1].get("content", "") if user_msgs else ""
    p = profile or {}
    fallback = f"{p.get('country', '')} {p.get('level', '')} {p.get('field', '')} {last_text[:200]}".strip()

    prompt_messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": f"Current profile: {json.dumps(p)}\nRecent conversation:\n{json.dumps(messages[-4:])}",
        },
    ]

    raw = ""
    try:
        raw = ask(prompt_messages, model=PLANNER_MODEL, temperature=0.1)
        res = parse_planner_json(raw, fallback_query=fallback)
        if res["queries"]:
            return res
    except Exception:
        pass

    if raw:
        try:
            retry_msgs = prompt_messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "Return ONLY valid JSON matching the schema, with no markdown fences."},
            ]
            retry_raw = ask(retry_msgs, model=PLANNER_MODEL, temperature=0.1)
            return parse_planner_json(retry_raw, fallback_query=fallback)
        except Exception:
            pass

    return parse_planner_json("", fallback_query=fallback)


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    client = get_embed_client()
    resp = client.embeddings.create(input=texts, model=EMBED_MODEL)
    return [item.embedding for item in resp.data]
