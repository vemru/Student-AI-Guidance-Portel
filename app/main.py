import re
from itertools import zip_longest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from app.models import ChatRequest, ChatResponse, Source, StudentProfile, Profile, strip_tracking_links
from app.prompts import FINAL_CITATION_CHECK, PLANNER_SYSTEM_PROMPT, build_counselor_prompt, detect_language, dominant_script, extract_profile_updates, format_counseling_plan
from app.retrieval import build_contextual_query
from app.sources import country_code, is_blocked, is_recent_publication, label_source, matches_region
import app.llm as llm
import app.retrieval as retrieval
import app.search as search

_MARKER_RE = re.compile(r"\[\s*(?:source\s*)?(\d+(?:\s*[,;]\s*\d+)*)\s*\]", re.IGNORECASE)
_COUNSELOR_LINE_RE = re.compile(r"(?:[-*]\s+)?(Warm|Fact|Check|Try|Ask|Unverified|Support):\s*(.+)", re.I)
_ACTION_RE = re.compile(r"(?:ask|check|compare|confirm|consult|contact|explore|find|look|pause|read|research|review|step|stop|take|try|use|verify|visit)\b", re.I)
_ACTION_LEAD_IN_RE = re.compile(r"^(?:please|you can(?: also)?)\s+", re.I)
_UNCERTAINTY_RE = re.compile(r"^I (?:couldn't|could not|cannot) (?:verify|confirm)\s+", re.I)
_SENTENCE_BREAK_RE = re.compile(r"(?<!\b[A-Za-z]\.)(?<=[.!?])\s+(?=[A-Z])")


def _valid_fact(text, source_count):
    markers = list(_MARKER_RE.finditer(text))
    return (bool(markers) and bool(text[:markers[0].start()].strip())
            and not text[markers[-1].end():].strip(" .!? ")
            and all(1 <= int(n) <= source_count for marker in markers for n in re.findall(r"\d+", marker[1])))


def _supported_scam_contacts(line, sources):
    text = _MARKER_RE.sub("", line)
    contacts = re.findall(r"\b\d{4,}\b|\b(?:[a-z0-9-]+\.)+(?:gov|in|org|com)\b", text, re.I)
    if not contacts:
        return True
    for marker in _MARKER_RE.finditer(line):
        for index in map(int, re.findall(r"\d+", marker[1])):
            if 1 <= index <= len(sources) and sources[index - 1]["label"] == "OFFICIAL":
                source = sources[index - 1]
                evidence = " ".join(source.get(key, "") for key in ("title", "passage", "url"))
                if all(re.search(rf"\b{re.escape(value)}\b", evidence, re.I) for value in contacts):
                    return True
    return False


def _route_answer(answer, sources, reply_script=""):
    lines = []
    for line in answer.splitlines():
        claim, _, quote = line.partition(" || ")
        if reply_script and dominant_script(claim.partition(":")[2]) != reply_script:
            continue
        markers = list(_MARKER_RE.finditer(claim))
        if len(markers) == 1 and claim.startswith("Fact:") and markers[0][1].isdigit():
            index = int(markers[0][1])
            if (1 <= index <= len(sources) and len(quote.split()) >= 5
                    and " ".join(quote.casefold().split()) in " ".join(sources[index - 1].get("passage", "").casefold().split())
                    and set(re.findall(r"\d+", _MARKER_RE.sub("", claim))) <= set(re.findall(r"\d+", quote))):
                lines.append(claim)
        elif not markers and claim.startswith(("Warm:", "Unverified:", "Ask:", "Check:", "Try:")):
            lines.append(claim)
    return "\n".join(lines)


def _plain_factual_records(lines):
    for line in lines:
        for text in _SENTENCE_BREAK_RE.split(line):
            if _UNCERTAINTY_RE.match(text):
                yield "unverified", text
            elif text.endswith("?"):
                yield "ask", text
            elif _ACTION_RE.match(_ACTION_LEAD_IN_RE.sub("", text)):
                yield "check", text
            else:
                yield "fact", text


def format_counselor_answer(answer, source_count, *, preserve_unlabeled=False, requires_evidence=False,
                            localized=False):
    raw_lines = [line.strip() for line in answer.splitlines() if line.strip()]
    records = []
    for line in raw_lines:
        match = _COUNSELOR_LINE_RE.fullmatch(line)
        if match:
            records.append((match[1].lower(), match[2].strip()))
        elif preserve_unlabeled:
            records.append(("plain", line))
    if all(kind == "plain" for kind, _ in records):
        if not requires_evidence or preserve_unlabeled:
            return answer
        records = _plain_factual_records(raw_lines)

    opening, support, lines, questions, omitted_fact = [], [], [], [], False
    for kind, text in records:
        if kind != "plain" and len(_SENTENCE_BREAK_RE.split(text)) > 1:
            omitted_fact |= kind == "fact"
            continue
        if kind == "warm":
            if not opening:
                opening.append(text)
        elif kind == "fact":
            if not _valid_fact(text, source_count):
                omitted_fact = True
                continue
            lines.append(text)
            requires_evidence = False
        elif kind == "unverified":
            if localized:
                lines.append(text)
            else:
                detail = _UNCERTAINTY_RE.sub("", text)
                lines.append(f"I couldn't verify {detail[:1].lower()}{detail[1:]}")
        elif kind == "ask":
            if text.endswith("?"):
                questions.append(text)
        elif kind in ("check", "try"):
            if localized or opening:
                lines.append(text)
            else:
                text = _ACTION_LEAD_IN_RE.sub("", text)
                action = text if _ACTION_RE.match(text) else f"{kind} {text[:1].lower()}{text[1:]}"
                lines.append(f"{action[:1].upper()}{action[1:]}")
        else:
            support.append(text)
    if not localized and (omitted_fact or requires_evidence) and not any(line.startswith("I couldn't verify") for line in lines):
        lines.insert(0, "I couldn't verify one of the details in this answer.")
    formatted = "\n\n".join(opening + support + lines + questions[:2])
    return formatted if localized else formatted or "I couldn't verify the details from the available sources."


def collapse_repeated_blocks(answer: str, previous: str = "") -> str:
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


def align_inline_citations(answer: str, cand_pos: dict[int, int]) -> str:
    answer = answer.replace("【", "[").replace("】", "]")  # normalize full-width markers
    answer = re.sub(r"[ \t]*\[\s*n\s*\]", "", answer, flags=re.I)

    def _fix(m):
        nums = [int(n) for n in re.findall(r"\d+", m.group(1))]
        kept = [str(cand_pos[n]) for n in nums if n in cand_pos]
        return f"[{', '.join(kept)}]" if kept else ""
    return _MARKER_RE.sub(_fix, answer)


ADVICE_RE = re.compile(r"should (i|we)|\bwhat\b|\bwhich\b|\bwhy\b|better than|is it worth|worth it", re.I)
DATA_QUERY_RE = re.compile(r"\b(fees?|cutoffs?|compare|comparison|rankings?|ranks?|list|seats?|table)\b", re.I)
WORD_LIMIT = 150


_ELIGIBLE_RE = re.compile(
    r"\b(you (?:are|'re|will be|would be) (?:fully )?eligible|makes? you (?:fully )?eligible|you qualify)\b", re.I)


def soften_eligibility(answer: str) -> str:
    # The model keeps asserting eligibility outright; soften it deterministically.
    def _fix(m):
        text = m.group(0).lower()
        if text.startswith("makes"):
            rep = "is one requirement; check the other eligibility criteria"
        elif "qualify" in text:
            rep = "you may qualify"
        else:
            rep = "you may be eligible"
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
    advice_query = is_general_advice(user_msg)
    prev_answer = next((m.content for m in reversed(req.messages) if m.role == "assistant"), "")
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
    system_prompt += format_counseling_plan(planner_result) + FINAL_CITATION_CHECK
    if topic == "route_comparison":
        system_prompt += (
            "\nComparison fact format: Fact: <claim in the student's language> [n] || <exact words from passage n>. "
            "Copy at least five consecutive words from passage n after || without translating them. "
            "Translate the claim before [n]; keep the original language only in the quote after ||. "
            "Use the exact spelling and punctuation of the passage for that quote. Put a supported fact for each route "
            "when available, including stated duration and start steps, before uncertainties or questions."
        )
    if language:
        system_prompt += f"\nReply in {language}. Sources may be in other languages; keep the reply in the student's language and writing script. Do not transliterate."
    if language == "Hinglish":
        system_prompt += " Use conversational Hindi mixed with English in Latin script."
    try:
        answer = llm.ask(msg_payloads, system=system_prompt, temperature=0.3)
    except Exception:
        raise HTTPException(status_code=502, detail="The counselor is unavailable. Please try again.") from None
    answer = answer.replace("【", "[").replace("】", "]")
    if topic == "route_comparison":
        answer = _route_answer(answer, candidate_sources, dominant_script(user_msg))
    if topic in ("admission_scam", "distress"):
        answer = "\n".join(line for line in answer.splitlines() if _supported_scam_contacts(line, candidate_sources))
    if topic == "admission_scam":
        answer = re.sub(r"(?im)^(?:(?:Unverified|Support):\s*)?(?:I couldn.t verify )?the requested details from the available sources\.?\s*$", "", answer)
    answer = format_counselor_answer(answer, len(candidate_sources),
                                     preserve_unlabeled=bool(skip_retrieval) or topic in ("crisis", "distress", "admission_scam"),
                                     requires_evidence=not skip_retrieval and topic not in ("distress", "admission_scam") and (needs_fresh or job_outlook),
                                     localized=bool(language and language != "English"))
    if not answer:
        raise HTTPException(status_code=502, detail="The counselor is unavailable. Please try again.")
    answer = soften_eligibility(answer)

    if not (breadth or skip_retrieval):
        answer = drop_unasked_diploma_advice(answer, user_msg)
        if advice_query:
            answer = strip_tables(answer)
        answer = collapse_repeated_blocks(answer, prev_answer)
        if advice_query:
            answer = truncate_words(answer)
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
