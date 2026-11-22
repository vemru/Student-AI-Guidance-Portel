import re
import time
from typing import Any, Optional
import app.llm as llm
import app.store as store


def build_contextual_query(query: str, profile: Any = None) -> str:
    if not query or not query.strip():
        return query
    if not profile:
        return query

    if hasattr(profile, "model_dump"):
        p_dict = profile.model_dump()
    elif isinstance(profile, dict):
        p_dict = profile
    else:
        return query

    level = (p_dict.get("level") or "").strip()
    stream = (p_dict.get("stream") or "").strip()
    state = (p_dict.get("state") or "").strip()
    category = (p_dict.get("category") or "").strip()
    goal = (p_dict.get("goal") or "").strip()

    # If all fields are empty, return query
    if not any([level, stream, state, category, goal]):
        return query

    q_lower = query.lower()

    def _term_present(val: str) -> bool:
        v_low = val.lower()
        if v_low in q_lower:
            return True
        parts = [p.strip() for p in re.split(r"[/(),]+", v_low) if p.strip()]
        if any(p in q_lower for p in parts if len(p) >= 2):
            return True
        if "lateral entry" in v_low and "lateral entry" in q_lower:
            return True
        if "d2d" in v_low and "d2d" in q_lower:
            return True
        return False

    missing_terms: list[str] = []
    if level and not _term_present(level):
        missing_terms.append(level)
    if stream and not _term_present(stream):
        missing_terms.append(stream)
    if state and not _term_present(state):
        missing_terms.append(state)
    if category and not _term_present(category):
        missing_terms.append(category)
    if goal and not _term_present(goal):
        clean_goal = re.sub(r"\(.*?\)", "", goal).strip() or goal
        missing_terms.append(clean_goal)

    if not missing_terms:
        return query

    words = query.strip().split()
    has_state = bool(state and _term_present(state))
    has_stream = bool(stream and _term_present(stream))

    # If query is short or generic (<= 15 words or lacks explicit state/stream keywords)
    is_short_or_generic = len(words) <= 15 or not (has_state and has_stream)
    if not is_short_or_generic:
        return query

    # Append missing profile keywords cleanly (cap appended context to 8 words max)
    appended_words: list[str] = []
    for term in missing_terms:
        for w in term.split():
            if len(appended_words) < 8:
                appended_words.append(w)
            else:
                break
        if len(appended_words) >= 8:
            break

    if not appended_words:
        return query

    return f"{query.strip()} {' '.join(appended_words)}"


SOURCE_PRIORITIES = {"library": 1.0, "official": 0.9, "api": 0.8, "other": 0.5}
DYNAMIC_TOPICS = {"job_outlook", "scholarship", "finance", "admission"}
DYNAMIC_KEYWORDS = ["fees", "fee", "cutoff", "cutoffs", "deadline", "deadlines", "salary", "hiring", "layoff"]
SOURCE_LABELS = {"official": "OFFICIAL", "api": "API", "library": "VERIFIED"}


def normalize_recency(fetched_at: int) -> float:
    if not fetched_at:
        return 0.5
    age_days = max(0, (time.time() - fetched_at) / 86400.0)
    if age_days <= 30:
        return 1.0
    return max(0.5, 1.0 - (age_days - 30) / 300.0) if age_days <= 180 else 0.5


def rank_chunk(chunk: dict) -> float:
    meta = chunk.get("metadata", {})
    return (0.70 * chunk.get("similarity", 0.0) + 0.15 * normalize_recency(meta.get("fetched_at", 0))
            + 0.15 * SOURCE_PRIORITIES.get(meta.get("source_type", "official"), 0.7))


def _date(meta: dict) -> str | None:
    fetched_at = meta.get("fetched_at")
    return meta.get("checked_at") or (time.strftime("%Y-%m-%d", time.gmtime(fetched_at)) if fetched_at else None)


def retrieve(query: str, country: str | None = None, topic: str | None = None,
             planner_needs_fresh: bool = False, top_k: int = 6, rerank: bool = True,
             alt_query: str | None = None) -> tuple[list[dict], bool]:
    if not query.strip():
        return [], True
    vec = llm.embed([query])
    if not vec:
        return [], True
    query_vec = vec[0]

    where_filter = None
    if country and country.lower() != "global":
        where_filter = {"country": {"$in": [country.upper(), "global"]}}
    raw_chunks = store.query_chunks(query_vec, n_results=20, where=where_filter)
    if alt_query and alt_query.strip() and alt_query.strip() != query.strip():
        try:
            alt_vec = llm.embed([alt_query.strip()])
            if alt_vec:
                raw_chunks = raw_chunks + store.query_chunks(alt_vec[0], n_results=20, where=where_filter)
        except Exception:
            planner_needs_fresh = True
    matches = {}
    for index, chunk in enumerate(raw_chunks):
        key = chunk.get("id") or index
        if key not in matches or chunk["similarity"] > matches[key]["similarity"]:
            matches[key] = chunk
    raw_chunks = list(matches.values())
    if where_filter and len(raw_chunks) < 3:
        try:
            fallback = store.query_chunks(query_vec, n_results=20, where=None)
        except Exception:
            fallback = []
            planner_needs_fresh = True
        for chunk in fallback:
            meta = chunk.get("metadata", {})
            if meta.get("source_type") == "library" and str(meta.get("country", "")).upper() not in (country.upper(), "GLOBAL"):
                continue
            if chunk.get("id") not in matches:
                raw_chunks.append(chunk)

    scored = []
    for c in raw_chunks:
        sim = c.get("similarity", 0.0)
        is_lib = c.get("metadata", {}).get("source_type") == "library"
        if sim >= (0.60 if is_lib else 0.20):  # library must be clearly on-topic
            c["score"] = rank_chunk(c) if rerank else sim
            scored.append(c)
    # Verified-library chunks lead regardless of raw score (PRD: library before web).
    scored.sort(key=lambda x: (x.get("metadata", {}).get("source_type") == "library", x["score"]), reverse=True)

    url_counts: dict[str, int] = {}
    selected: list[dict] = []
    for c in scored:
        url = c.get("metadata", {}).get("source_url", "")
        if url_counts.get(url, 0) < 2:
            url_counts[url] = url_counts.get(url, 0) + 1
            selected.append(c)
        if len(selected) >= top_k:
            break

    now = time.time()
    stale = any(now - c["metadata"].get("fetched_at", 0) >
                c["metadata"].get("ttl_days", 30) * 86400 for c in selected)
    query_words = set(re.findall(r"\b\w+\b", query.lower()))
    needs_live = (planner_needs_fresh or (isinstance(topic, str) and topic in DYNAMIC_TOPICS)
                  or any(kw in query_words for kw in DYNAMIC_KEYWORDS)
                  or len(selected) < 2 or stale or selected[0].get("similarity", 0.0) < 0.40)
    return selected, needs_live


def build_numbered_context(chunks: list[dict], live_results: list[dict] | None = None,
                           max_sources: int = 6) -> tuple[str, list[dict]]:
    # Verified-library chunks first (highest trust), then live snippets, then official chunks.
    lib = [c for c in chunks if c.get("metadata", {}).get("source_type") == "library"]
    rest = [c for c in chunks if c.get("metadata", {}).get("source_type") != "library"]
    lines, sources, seen_urls = [], [], set()

    def add(title: str, url: str, snippet: str, date_str: str | None, label: str, body: str, date_label: str) -> bool:
        key = url.rstrip("/")
        if not url or key in seen_urls:
            return False
        seen_urls.add(key)
        idx = len(sources) + 1
        sources.append({"id": f"s{idx}", "title": title, "url": url,
                        "snippet": snippet, "date": date_str, "label": label})
        date_note = f"{date_label} {date_str}" if date_str else "date unknown"
        lines.append(f"[{idx}] {title} ({label}, {date_note}, {url}):\n{body}\n")
        return len(sources) >= max_sources

    for c in lib:
        meta = c.get("metadata", {})
        if add(meta.get("title", "Verified Fact")[:200], meta.get("source_url", ""),
               c.get("text", "")[:250], _date(meta), SOURCE_LABELS["library"], c.get("text", ""), "last checked"):
            return "\n".join(lines), sources

    for item in (live_results or []):
        if add(item.get("title", "Web Source")[:200], item.get("url", ""), item.get("snippet", "")[:400],
               item.get("date"), item.get("label", "OTHER"), item.get("snippet", "")[:400], "published"):
            return "\n".join(lines), sources

    for c in rest:
        meta = c.get("metadata", {})
        if add(meta.get("title", "Official Source")[:200], meta.get("source_url", ""),
               c.get("text", "")[:250], _date(meta),
               SOURCE_LABELS.get(meta.get("source_type", "official"), "OTHER"), c.get("text", ""), "last checked"):
            break

    return "\n".join(lines), sources
