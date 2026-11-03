import re
from fastapi import FastAPI, HTTPException
from app.models import ChatRequest, ChatResponse, Source
from app.prompts import PLANNER_SYSTEM_PROMPT, build_counselor_prompt
import app.llm as llm
import app.retrieval as retrieval
import app.search as search

from fastapi.staticfiles import StaticFiles

_MARKER_RE = re.compile(r"\[(?:source\s*)?(\d+)\]", re.IGNORECASE)


def collapse_repeated_blocks(answer: str) -> str:
    # Drop consecutive or seen duplicated substantial blocks (>40 chars).
    out, seen = [], set()
    for block in re.split(r"\n{2,}", answer):
        norm = " ".join(block.split())
        if norm and ((out and norm == " ".join(out[-1].split())) or (len(norm) > 40 and norm in seen)):
            continue
        out.append(block)
        if norm:
            seen.add(norm)
    return "\n\n".join(out)


def align_inline_citations(answer: str, cand_pos: dict[int, int]) -> str:
    # Renumber [n] to printed-list positions; strip dangling markers.
    def _fix(m):
        n = int(m.group(1))
        return f"[{cand_pos[n]}]" if n in cand_pos else ""
    return _MARKER_RE.sub(_fix, answer)


app = FastAPI(title="Student AI Guidance Portal")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.messages:
        raise HTTPException(status_code=400, detail="Messages list cannot be empty")

    msg_payloads = [{"role": m.role, "content": m.content} for m in req.messages]
    current_profile = req.profile.model_dump() if req.profile else {}

    try:
        planner_result = llm.plan(msg_payloads, current_profile, PLANNER_SYSTEM_PROMPT)
    except Exception:
        planner_result = {"profile_update": {}, "topic": "general",
                          "needs_fresh": True, "queries": []}

    profile_update = planner_result.get("profile_update", {})
    updated_profile = {**current_profile, **{k: v for k, v in profile_update.items() if v is not None}}

    queries = planner_result.get("queries", [])
    last_user_msg = [m.content for m in req.messages if m.role == "user"][-1]
    query_text = queries[0] if queries else last_user_msg

    country = updated_profile.get("country")
    topic = planner_result.get("topic")
    needs_fresh = planner_result.get("needs_fresh", False)

    chunks, needs_live = retrieval.retrieve(
        query=query_text,
        country=country,
        topic=topic,
        planner_needs_fresh=needs_fresh,
        top_k=6,
    )

    live_results = []
    if needs_live:
        search_queries = queries[:3] if queries else [query_text]
        is_job_query = topic == "job_outlook" or "job" in query_text.lower()
        for q in search_queries:
            try:
                results = search.web_search(q, num_results=5, prefer_recent=is_job_query)
                live_results.extend(results)
            except Exception:
                pass
            if len(live_results) >= 6:
                break

    context_text, candidate_sources = retrieval.build_numbered_context(chunks, live_results=live_results, max_sources=6)
    system_prompt = build_counselor_prompt(updated_profile, context_text=context_text)

    try:
        answer = llm.ask(msg_payloads, system=system_prompt, temperature=0.6)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM communication error: {str(e)}")

    # Sources cited by [n] markers (or URL mention) become the printed list;
    # inline markers are then renumbered to that list's positions so the text
    # and the list never disagree; markers with no printed target are stripped.
    cited_nums = {int(m) for m in re.findall(r"\[(?:source\s*)?(\d+)\]", answer, re.IGNORECASE)}
    cited_sources, marker_positions = [], {}
    for idx, s in enumerate(candidate_sources, start=1):
        if idx in cited_nums or s.get("url", "") in answer:
            cited_sources.append(Source(**s))
            marker_positions[idx] = len(cited_sources)

    answer = align_inline_citations(collapse_repeated_blocks(answer), marker_positions)

    return ChatResponse(
        answer=answer,
        sources=cited_sources,
        profile_update=profile_update,
    )


app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/", StaticFiles(directory="static", html=True), name="root")
