import re
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from app.models import ChatRequest, ChatResponse, Source, StudentProfile, Profile
from app.prompts import PLANNER_SYSTEM_PROMPT, build_counselor_prompt, extract_profile_updates
from app.retrieval import build_contextual_query
import app.llm as llm
import app.retrieval as retrieval
import app.search as search

_MARKER_RE = re.compile(r"\[\s*(?:source\s*)?(\d+(?:\s*[,;]\s*\d+)*)\s*\]", re.IGNORECASE)


def collapse_repeated_blocks(answer: str, previous: str = "") -> str:
    # Consecutive duplicate lines go first; then blocks seen in the previous reply.
    lines = []
    for line in answer.split("\n"):
        if lines and len(line.split()) >= 8 and " ".join(line.split()) == " ".join(lines[-1].split()):
            continue
        lines.append(line)
    pieces, seen = [], set()
    for block in re.split(r"\n{2,}", previous or ""):
        norm = " ".join(block.split())
        if len(norm) > 40:
            seen.add(norm)
    for block in re.split(r"\n{2,}", "\n".join(lines)):
        norm = " ".join(block.split())
        if norm and ((pieces and norm == " ".join(pieces[-1].split())) or (len(norm) > 40 and norm in seen)):
            continue
        pieces.append(block)
        if norm:
            seen.add(norm)
    if not pieces and previous:
        blocks = [b.strip() for b in re.split(r"\n{2,}", answer) if b.strip()]
        return blocks[-1] if blocks else answer
    return "\n\n".join(pieces)


def cite_missing_facts(answer: str, candidates: list[dict]) -> str:
    # If the model quotes a source's figure but forgets every marker, add the first matching one.
    if re.search(r"[\[【]\s*\d+\s*[\]】]", answer):
        return answer
    for idx, s in enumerate(candidates, start=1):
        for num in re.findall(r"\d[\d,]{2,}", s.get("snippet", "")):
            if num in answer:
                return answer.replace(num, f"{num} [{idx}]", 1)
    return answer


def align_inline_citations(answer: str, cand_pos: dict[int, int]) -> str:
    answer = answer.replace("【", "[").replace("】", "]")  # normalize full-width markers

    def _fix(m):
        nums = [int(n) for n in re.findall(r"\d+", m.group(1))]
        kept = [str(cand_pos[n]) for n in nums if n in cand_pos]
        return f"[{', '.join(kept)}]" if kept else ""
    return _MARKER_RE.sub(_fix, answer)


ADVICE_RE = re.compile(r"should (i|we)|\bwhat\b|\bwhich\b|\bwhy\b|better than|is it worth|worth it", re.I)
DATA_QUERY_RE = re.compile(r"\b(fees?|cutoffs?|compare|comparison|rankings?|ranks?|list|seats?|table)\b", re.I)
INDIA_HINT_RE = re.compile(
    r"\b(jee|neet|nda|cuet|bitsat|iit|nit|upsc|gate|aicte|cbse|icse|12th|10th|class 12|class 10"
    r"|india|indian|telangana|andhra|maharashtra|karnataka|gujarat|tamil|kerala|punjab|bihar|bengal|delhi)\b", re.I)
ABROAD_ASK_RE = re.compile(
    r"\b(abroad|overseas|immigration|visa)\b|canada|australia|new zealand|\buk\b|\busa\b|\bgermany\b|europe", re.I)
FOREIGN_RE = re.compile(
    r"canada|canadian|australia|australian|united kingdom|united states|\buk\b|\busa\b|europe|germany"
    r"|\bcad\b|\busd\b|\baud\b|\bgbp\b", re.I)
CAREER_HINT_RE = re.compile(
    r"\b(jobs?|careers?|salar(?:y|ies)|apprentices?hips?|placements?|hiring)\b", re.I)

DIAGNOSTIC_QUESTIONS = ("So the advice fits your case: what are your current stage and stream, "
                        "your recent marks, your goal, your budget, and your country or state?")
DIAG_FIELDS = ("country", "level", "field", "marks", "goal", "budget")
WORD_LIMIT = 150


_ELIGIBLE_RE = re.compile(
    r"\b(you (?:are|'re) (?:fully )?eligible|makes? you (?:fully )?eligible|you qualify)\b", re.I)


def soften_eligibility(answer: str) -> str:
    # The model keeps asserting eligibility outright; soften it deterministically.
    def _fix(m):
        text = m.group(0).lower()
        if text.startswith("makes"):
            rep = "is one requirement; check the other eligibility criteria"
        elif "qualify" in text:
            rep = "you may qualify"
        else:
            rep = "you may be eligible only if you also meet the other cited criteria"
        return rep[0].upper() + rep[1:] if m.group(0)[0].isupper() else rep
    return _ELIGIBLE_RE.sub(_fix, answer)


def drop_unasked_diploma_advice(answer: str, user_msg: str) -> str:
    # The model reuses the diploma-after-12th verdict even when nobody asked about it.
    if "diploma" in user_msg.lower():
        return answer
    cleaned = re.sub(r"[^.\n]*diploma after 12th[^.\n]*\.\s*", "", answer, flags=re.I)
    return re.sub(r" {2,}", " ", cleaned).strip() or answer


def truncate_words(answer: str, limit: int = WORD_LIMIT) -> str:
    kept, used = [], 0
    for line in answer.split("\n"):
        words = line.split()
        if used + len(words) > limit:
            if used:
                break
            kept.append(" ".join(words[:limit]))
            break
        kept.append(line)
        used += len(words)
    return "\n".join(kept)


def is_general_advice(query: str) -> bool:
    # Data queries (compare colleges, fees) may keep tables; advice must not get them.
    return bool(ADVICE_RE.search(query)) and not DATA_QUERY_RE.search(query)


def strip_tables(answer: str) -> str:
    kept = [l for l in answer.split("\n")
            if not l.lstrip().startswith("|") and not re.fullmatch(r"[\s|:\-]+", l)]
    if not kept:
        return answer  # whole reply was one table; show it rather than an empty reply
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def filter_live_results(results: list[dict], career_query: bool) -> list[dict]:
    # Facts need official sources; career blogs are context only; community posts never.
    allowed = {"OFFICIAL", "OTHER"} if career_query else {"OFFICIAL"}
    return [r for r in results if r.get("label", "OTHER") in allowed]


def is_foreign_result(r: dict) -> bool:
    url = r.get("url", "")
    host = url.split("://", 1)[-1].split("/", 1)[0].lower()
    return bool(FOREIGN_RE.search(url)
                or host.endswith((".ca", ".uk", ".au", ".us", ".nz", ".za", ".de", ".edu", ".eu"))
                or FOREIGN_RE.search(r.get("title", "") + " " + r.get("snippet", "")))


def scrub_foreign(answer: str) -> str:
    kept = [l for l in answer.split("\n") if not FOREIGN_RE.search(l)]
    if not kept:
        return answer  # whole reply was foreign; show it rather than an empty reply
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


app = FastAPI(title="Student AI Guidance Portal")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.messages and not req.message:
        raise HTTPException(status_code=400, detail="Messages list cannot be empty")

    user_msg = req.message or next((m.content for m in reversed(req.messages) if m.role == "user"), "")
    if not user_msg and req.messages:
        user_msg = req.messages[-1].content

    merged_profile, auto_updated_fields = extract_profile_updates(user_msg, req.profile)
    contextual_query = build_contextual_query(user_msg, merged_profile)

    msg_payloads = [{"role": m.role, "content": m.content} for m in req.messages]
    if not msg_payloads and user_msg:
        msg_payloads = [{"role": "user", "content": user_msg}]

    current_profile = merged_profile.model_dump()

    try:
        planner_result = llm.plan(msg_payloads, current_profile, PLANNER_SYSTEM_PROMPT)
    except Exception:
        planner_result = {"profile_update": {}, "topic": "general", "needs_fresh": True, "queries": []}

    profile_update = {k: v.strip()[:200] for k, v in planner_result.get("profile_update", {}).items()
                      if k in Profile.model_fields and isinstance(v, str) and v.strip()}
    updated_profile = {**current_profile, **profile_update}
    queries = planner_result.get("queries", [])
    search_query = planner_result.get("search_query") or (queries[0] if queries else contextual_query)
    market_query = planner_result.get("market_query", "")

    advice_query = is_general_advice(user_msg)
    prev_answer = next((m.content for m in reversed(req.messages) if m.role == "assistant"), "")
    asks_abroad = bool(ABROAD_ASK_RE.search(user_msg) or ABROAD_ASK_RE.search(search_query))
    india_only = (bool(INDIA_HINT_RE.search(user_msg) or INDIA_HINT_RE.search(search_query) or merged_profile.state)
                  and not asks_abroad)
    country = updated_profile.get("country")
    if not (country and len(country) == 2 and country.isalpha()):
        country = "IN" if merged_profile.state else None
    topic = planner_result.get("topic")
    needs_fresh = planner_result.get("needs_fresh", False)

    chunks, needs_live = retrieval.retrieve(query=search_query, country=country, topic=topic,
                                            planner_needs_fresh=needs_fresh, top_k=6,
                                            alt_query=user_msg)
    # Verified-library matches are the gold standard; otherwise live search must run
    # unless at least two strong local chunks already cover the question.
    verified = [c for c in chunks if c["metadata"].get("source_type") == "library"
                and c.get("similarity", 0) >= 0.62]
    strong_local = sum(c.get("similarity", 0) >= 0.40 for c in chunks)
    if len(verified) >= 2 and not market_query:
        chunks, needs_live = verified, False
    elif market_query or strong_local < 2:
        needs_live = True

    live_results = []
    if needs_live:
        qs = list(dict.fromkeys(q for q in (search_query, market_query) if q))[:2] or [search_query]
        is_job = bool(market_query) or topic == "job_outlook" or "job" in user_msg.lower()

        def _search(q: str) -> list[dict]:
            try:
                return search.web_search(q, num_results=5, prefer_recent=is_job)
            except Exception:
                return []

        with ThreadPoolExecutor(max_workers=2) as pool:
            live_results = search.merge_results(list(pool.map(_search, qs)))
        live_results = filter_live_results(
            live_results,
            career_query=bool(market_query) and bool(CAREER_HINT_RE.search(user_msg)))
    if india_only:
        live_results = [r for r in live_results if not is_foreign_result(r)]

    context_text, candidate_sources = retrieval.build_numbered_context(
        chunks, live_results=live_results, max_sources=6)
    system_prompt = build_counselor_prompt(merged_profile, context_text=context_text)

    try:
        answer = llm.ask(msg_payloads, system=system_prompt, temperature=0.3)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM communication error: {str(e)}")
    answer = soften_eligibility(answer)
    answer = drop_unasked_diploma_advice(answer, user_msg)

    # Guardrails: no tables in advice, no foreign context for India-implied queries,
    # no repeats of the previous reply, word cap on advice, diagnostics when profile is empty.
    if advice_query:
        answer = strip_tables(answer)
    if india_only:
        answer = scrub_foreign(answer)
    answer = collapse_repeated_blocks(answer, prev_answer)
    needs_diag = (advice_query and not any(updated_profile.get(f) for f in DIAG_FIELDS)
                  and "?" not in answer)
    if advice_query:
        answer = truncate_words(answer)
    if needs_diag:
        answer += "\n\n" + DIAGNOSTIC_QUESTIONS

    # Keep only sources actually cited; renumber inline markers to the printed list.
    answer = cite_missing_facts(answer, candidate_sources)
    answer = answer.replace("【", "[").replace("】", "]")  # normalize before counting citations
    cited_nums = {int(n) for m in _MARKER_RE.finditer(answer) for n in re.findall(r"\d+", m.group(1))}
    cited_sources, marker_positions = [], {}
    for idx, s in enumerate(candidate_sources, start=1):
        if idx in cited_nums or s.get("url", "") in answer:
            cited_sources.append(Source(**s))
            marker_positions[idx] = len(cited_sources)
    answer = align_inline_citations(answer, marker_positions)

    return ChatResponse(
        answer=answer,
        sources=cited_sources,
        profile_update=profile_update,
        profile=merged_profile,
        auto_updated_fields=auto_updated_fields,
    )


app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/", StaticFiles(directory="static", html=True), name="root")
