import json
import os
import re
import sys
import time
from dotenv import load_dotenv
from openai import APIConnectionError, OpenAI

load_dotenv()

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "openrouter/free")
PLANNER_MODEL = os.getenv("PLANNER_MODEL") or LLM_MODEL
LLM_FALLBACK_BASE_URL = os.getenv("LLM_FALLBACK_BASE_URL", "")
LLM_FALLBACK_API_KEY = os.getenv("LLM_FALLBACK_API_KEY", "")
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "")
EMBED_BASE_URL = os.getenv("EMBED_BASE_URL", "http://localhost:11434/v1")
EMBED_API_KEY = os.getenv("EMBED_API_KEY", "ollama")
EMBED_MODEL = os.getenv("EMBED_MODEL", "embeddinggemma:300m")


def get_llm_client() -> OpenAI:
    return OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY or "dummy", timeout=30, max_retries=0)


def get_embed_client() -> OpenAI:
    return OpenAI(base_url=EMBED_BASE_URL, api_key=EMBED_API_KEY or "dummy", timeout=30, max_retries=0)


def get_fallback_client() -> OpenAI | None:
    if not (LLM_FALLBACK_BASE_URL and LLM_FALLBACK_API_KEY and LLM_FALLBACK_MODEL):
        return None
    return OpenAI(base_url=LLM_FALLBACK_BASE_URL, api_key=LLM_FALLBACK_API_KEY, timeout=30, max_retries=0)


def _complete(client: OpenAI, model_name: str, payload: list, temperature: float) -> str:
    resp = client.chat.completions.create(model=model_name, messages=payload, temperature=temperature)
    if not getattr(resp, "choices", None):
        err = (getattr(resp, "model_extra", {}) or {}).get("error") or resp
        raise RuntimeError(f"upstream refusal for {model_name}: {err}")
    return resp.choices[0].message.content or ""


def _complete_with_retry(client, model, payload, temperature, provider):
    delays = (2, 5, 10)
    for attempt in range(1, len(delays) + 2):
        try:
            return _complete(client, model, payload, temperature)
        except Exception as exc:
            if getattr(exc, "status_code", None) != 503:
                raise
            print(f"{provider} LLM returned 503 on attempt {attempt}/{len(delays) + 1}",
                  file=sys.stderr)
            if attempt > len(delays):
                raise
            time.sleep(delays[attempt - 1])


def _is_provider_failure(exc: BaseException) -> bool:
    if isinstance(exc, APIConnectionError):
        return True
    code = getattr(exc, "status_code", None)
    return (code in (401, 402, 403, 404, 429) or code >= 500) if isinstance(code, int) else isinstance(exc, RuntimeError)


def ask(messages: list[dict], model: str | None = None, system: str | None = None, temperature: float = 0.5) -> str:
    payload = ([{"role": "system", "content": system}] if system else []) + messages
    try:
        return _complete_with_retry(get_llm_client(), model or LLM_MODEL, payload, temperature, "primary")
    except Exception as primary:
        fb_client = get_fallback_client()
        if not _is_provider_failure(primary) or fb_client is None:
            raise
        code = getattr(primary, "status_code", None)
        print(f"primary LLM failed ({code if isinstance(code, int) else type(primary).__name__}), using fallback",
              file=sys.stderr)
        try:
            return _complete_with_retry(fb_client, LLM_FALLBACK_MODEL, payload, temperature, "fallback")
        except Exception as fb:
            raise RuntimeError(f"primary failed ({primary}); fallback failed ({fb})") from fb


def clean_json_str(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"\n?```$", "", re.sub(r"^```[a-zA-Z]*\n?", "", cleaned))
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    return match.group(0) if match else cleaned


def _fallback_plan(fallback_query: str) -> dict:
    q = fallback_query.strip()
    return {"profile_update": {}, "topic": "general", "needs_fresh": True, "invalid": True,
            "queries": [q] if q else [], "search_query": q, "market_query": ""}


def parse_planner_json(raw: str, fallback_query: str = "") -> dict:
    try:
        data = json.loads(clean_json_str(raw))
        if isinstance(data, dict) and data.keys() & {"profile_update", "search_query", "market_query", "queries"}:
            breadth = data.get("question_breadth")
            breadth = breadth if breadth in ("broad", "specific") else None
            labels = ("interests", "goal", "stage", "location", "board", "program", "institution",
                      "marks", "budget", "time", "constraints", "year")
            missing = data.get("missing_info")
            missing_info = []
            if isinstance(missing, list):
                for item in missing:
                    if item in labels and item not in missing_info:
                        missing_info.append(item)
            profile_update = data.get("profile_update")
            if not isinstance(profile_update, dict):
                profile_update = {}
            raw_queries = data.get("queries")
            parts = [q.strip()[:300] for q in raw_queries if isinstance(q, str) and q.strip()] if isinstance(raw_queries, list) else []
            search_q = data.get("search_query")
            search_country = data.get("search_country")
            search_country = search_country if isinstance(search_country, str) else None
            market_q = data.get("market_query")
            needs_fresh = data.get("needs_fresh") is True
            topic = data.get("topic", "general")
            topic = topic if isinstance(topic, str) else "general"
            skip_retrieval = bool(topic in ("crisis", "off_topic", "distress")
                                  and not needs_fresh and not parts and isinstance(search_q, str)
                                  and isinstance(market_q, str) and not (search_q.strip() or market_q.strip()))
            if not isinstance(search_q, str) or not search_q.strip():
                search_q = parts[0] if parts else ""
            search_q = search_q.strip()
            market_q = market_q.strip() if isinstance(market_q, str) else ""
            if not (search_q or market_q or skip_retrieval):
                search_q = fallback_query.strip()
            queries = list(dict.fromkeys(q for q in (*parts, search_q, market_q) if q))[:3]
            if topic == "route_comparison" and len(queries) == 2:
                first, second = queries
                queries.append(f"{first[:130]} {second[:130]} concurrent study official rules")
            return {"profile_update": profile_update, "topic": topic,
                    "needs_fresh": needs_fresh,
                    "question_breadth": breadth, "missing_info": missing_info[:2],
                    "skip_retrieval": skip_retrieval,
                    "search_query": search_q, "search_country": search_country,
                    "market_query": market_q, "queries": queries}
    except Exception:
        pass
    return _fallback_plan(fallback_query)


def plan(messages: list[dict], profile: dict | None, system_prompt: str) -> dict:
    user_msgs = [m for m in messages if m.get("role") == "user"]
    last_text = user_msgs[-1].get("content", "") if user_msgs else ""
    p = profile or {}
    fallback = f"{p.get('country', '')} {p.get('level', '')} {p.get('field', '')} {last_text[:200]}".strip()
    prompt_messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Current profile: {json.dumps(p)}\nRecent conversation:\n{json.dumps(messages[-4:])}"},
    ]
    raw = ""
    try:
        raw = ask(prompt_messages, model=PLANNER_MODEL, temperature=0.1)
        res = parse_planner_json(raw, fallback_query=fallback)
        if not res.get("invalid") and (res["queries"] or res.get("skip_retrieval")):
            return res
    except Exception:
        pass
    if raw:
        try:
            retry_msgs = prompt_messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "Return ONLY valid JSON matching the schema, with no markdown fences."},
            ]
            res = parse_planner_json(ask(retry_msgs, model=PLANNER_MODEL, temperature=0.1), fallback_query=fallback)
            if not res.get("invalid"):
                return res
        except Exception:
            pass
    return {**_fallback_plan(""), "skip_retrieval": True}


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    resp = get_embed_client().embeddings.create(input=texts, model=EMBED_MODEL)
    return [item.embedding for item in resp.data]
