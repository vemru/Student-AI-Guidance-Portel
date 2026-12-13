import re
from itertools import zip_longest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from app.models import ChatRequest, ChatResponse, Source, StudentProfile, Profile, strip_tracking_links
from app.prompts import PLANNER_SYSTEM_PROMPT, build_counselor_prompt, detect_language, extract_profile_updates, format_counseling_plan
from app.retrieval import build_contextual_query
from app.sources import country_code, is_blocked, is_recent_publication, label_source, matches_region
import app.llm as llm
import app.retrieval as retrieval
import app.search as search

_MARKER_RE = re.compile(r"\[\s*(?:source\s*)?(\d+(?:\s*[,;]\s*\d+)*)\s*\]", re.IGNORECASE)
_BARE_URL_RE = re.compile(r"(?<![\w/@])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?", re.IGNORECASE)


def strip_unverified_bare_urls(answer: str, context_text: str) -> str:
    """Drop a bare URL when no retrieved passage contains that exact address."""
    def _keep(match):
        token = match.group(0)
        if re.fullmatch(r"[A-Z]\.[A-Z][a-z]+", token):
            return token
        return token if token in context_text else ""
    return _BARE_URL_RE.sub(_keep, answer)


def align_inline_citations(answer: str, cand_pos: dict[int, int]) -> str:
    answer = answer.replace("【", "[").replace("】", "]")  # normalize full-width markers
    answer = re.sub(r"[ \t]*\[\s*n\s*\]", "", answer, flags=re.I)

    def _fix(m):
        nums = [int(n) for n in re.findall(r"\d+", m.group(1))]
        kept = [str(cand_pos[n]) for n in nums if n in cand_pos]
        return f"[{', '.join(kept)}]" if kept else ""
    return _MARKER_RE.sub(_fix, answer)


def filter_live_results(results: list[dict], country: str | None) -> list[dict]:
    return [dict(result, label="OFFICIAL") for result in results
            if label_source(result.get("url", "")) == "OFFICIAL"
            and not is_blocked(result["url"])
            and matches_region(country, result["url"], result.get("title", ""), result.get("region"))]


app = FastAPI(title="Student AI Guidance Portal")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.messages:
        raise HTTPException(status_code=400, detail="Messages list cannot be empty")
    user_msg = req.messages[-1].content
    language = detect_language(user_msg)
    msg_payloads = [{"role": m.role, "content": m.content} for m in req.messages]
    current_profile = (req.profile or StudentProfile()).model_dump(include=set(Profile.model_fields))

    try:
        planner_result = llm.plan(msg_payloads, current_profile, PLANNER_SYSTEM_PROMPT)
    except Exception:
        planner_result = {"skip_retrieval": True}

    profile_update = {k: v.strip()[:200] for k, v in planner_result.get("profile_update", {}).items()
                      if k in Profile.model_fields and isinstance(v, str) and v.strip()}
    updated_profile = {**current_profile, **profile_update}
    breadth = planner_result.get("question_breadth")
    skip_retrieval = planner_result.get("skip_retrieval")
    if breadth or skip_retrieval:
        if profile_update.get("field"):
            updated_profile["stream"] = profile_update["field"]
        panel = dict(updated_profile)
        panel.pop("field", None)
        merged_profile = StudentProfile(**panel)
        auto_updated_fields = [k for k in panel if current_profile.get(k) != panel[k]]
    else:
        merged_profile, auto_updated_fields = extract_profile_updates(user_msg, req.profile)
        for field in ("state", "country"):
            if field in profile_update and getattr(merged_profile, field) != profile_update[field]:
                setattr(merged_profile, field, profile_update[field])
                if field not in auto_updated_fields:
                    auto_updated_fields.append(field)
        merged_profile.sanitize()

    queries = planner_result.get("queries", [])
    search_query = (planner_result.get("search_query") or
                    (queries[0] if queries else build_contextual_query(user_msg, req.profile)))
    market_query = planner_result.get("market_query", "")
    country = country_code(planner_result.get("search_country")) or country_code(updated_profile.get("country"))
    country = None if country == "GLOBAL" else country
    topic = planner_result.get("topic")
    if topic in ("distress", "admission_scam"):
        skip_retrieval = not country
        service = "current national mental health helpline ministry of health" if topic == "distress" else "national cybercrime reporting portal financial fraud helpline"
        search_query, market_query = f"official government {service} {country}", ""
    needs_fresh = planner_result.get("needs_fresh", False) or topic in ("distress", "admission_scam", "route_comparison")
    job_outlook = topic == "job_outlook" or (bool(market_query) and topic != "route_comparison")

    qs = [search_query, market_query] if job_outlook else queries or [search_query]
    if topic in ("distress", "admission_scam"):
        qs = [search_query]
    qs = list(dict.fromkeys(q for q in qs if q))[:3]
    split_query = len(qs) > 1 and not job_outlook
    chunks, needs_live = [], False
    if not skip_retrieval:
        batches = [retrieval.retrieve(query=q, country=country, topic=topic,
                    planner_needs_fresh=needs_fresh, top_k=3 if split_query else 6,
                    alt_query=None if split_query or topic == "distress" else user_msg,
                    regional_only=True) for q in (qs if split_query else [search_query])]
        chunks = retrieval.merge_query_chunks([batch for batch, _ in batches])
        chunks = retrieval.filter_regional_chunks(chunks, country)
        needs_live = (any(live for _, live in batches) or needs_fresh or job_outlook or split_query
                      or not retrieval.has_two_strong_sources(chunks))
    live_results = []
    if needs_live:
        def _search(q: str) -> list[dict]:
            try:
                results = search.web_search(q, num_results=3 if topic == "route_comparison" else 5, prefer_recent=job_outlook, country=country)
            except Exception:
                return []
            return [result for result in filter_live_results(results, country)
                    if (result.get("snippet") or "").strip()
                    and (not job_outlook and (topic != "distress" or not result.get("date")) or is_recent_publication(result.get("date")))]

        with ThreadPoolExecutor(max_workers=len(qs) or 1) as pool:
            live_batches = list(pool.map(_search, qs))
            if split_query:
                live_batches = list(zip_longest(*live_batches, fillvalue=None))
            live_results = search.merge_results([[row for row in batch if row] for batch in live_batches])
        if job_outlook and not live_results:
            after = date.today() - timedelta(days=365)
            live_results = search.merge_results([_search(f"{market_query or search_query} after:{after}")])

    context_text, candidate_sources = retrieval.build_numbered_context(
        [] if job_outlook else chunks, live_results=live_results, max_sources=6,
        prefer_live=topic != "route_comparison" and (bool(needs_fresh or market_query) or topic in retrieval.DYNAMIC_TOPICS))
    system_prompt = build_counselor_prompt(updated_profile, context_text=context_text)
    system_prompt += format_counseling_plan(planner_result)
    if language:
        system_prompt += f"\nReply in {language}. Sources may be in other languages; keep the reply in the student's language and writing script. Do not transliterate."
    if language == "Hinglish":
        system_prompt += " Use conversational Hindi mixed with English in Latin script."
    try:
        answer = llm.ask(msg_payloads, system=system_prompt, temperature=0.3)
    except Exception:
        raise HTTPException(status_code=502, detail="The counselor is unavailable. Please try again.") from None
    answer = answer.replace("【", "[").replace("】", "]").strip()
    answer = strip_unverified_bare_urls(answer, context_text).strip()
    if not answer:
        raise HTTPException(status_code=502, detail="The counselor is unavailable. Please try again.")

    cited_nums = {int(n) for m in _MARKER_RE.finditer(answer) for n in re.findall(r"\d+", m.group(1))}
    cited_sources, marker_positions = [], {}
    for idx, s in enumerate(candidate_sources, start=1):
        if idx in cited_nums or s.get("url", "") in answer:
            cited_sources.append(Source(**{key: strip_tracking_links(value) if isinstance(value, str) else value for key, value in s.items()}))
            marker_positions[idx] = len(cited_sources)
    answer = align_inline_citations(answer, marker_positions)
    return ChatResponse(
        answer=strip_tracking_links(answer),
        sources=cited_sources,
        profile_update=profile_update,
        profile=merged_profile,
        auto_updated_fields=auto_updated_fields,
    )


app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/", StaticFiles(directory="static", html=True), name="root")
