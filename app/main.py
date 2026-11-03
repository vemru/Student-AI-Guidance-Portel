import re
from fastapi import FastAPI, HTTPException
from app.models import ChatRequest, ChatResponse, Source
from app.prompts import PLANNER_SYSTEM_PROMPT, build_counselor_prompt
import app.llm as llm
import app.retrieval as retrieval
import app.search as search

from fastapi.staticfiles import StaticFiles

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
        planner_result = {
            "profile_update": {},
            "topic": "general",
            "needs_fresh": True,
            "queries": [],
        }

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

    # Extract cited sources based on [n] markers in answer
    cited_nums = {int(m) for m in re.findall(r"\[(?:source\s*)?(\d+)\]", answer, re.IGNORECASE)}
    cited_sources = []
    for idx, s in enumerate(candidate_sources, start=1):
        if idx in cited_nums or s.get("url", "") in answer:
            cited_sources.append(Source(**s))

    return ChatResponse(
        answer=answer,
        sources=cited_sources,
        profile_update=profile_update,
    )


app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/", StaticFiles(directory="static", html=True), name="root")
