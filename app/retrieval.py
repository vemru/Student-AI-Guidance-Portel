from itertools import zip_longest
import logging
import re
import sqlite3
import time
from datetime import date
from typing import Any, Optional
from chromadb.errors import ChromaError
from openai import OpenAIError
import app.llm as llm
import app.store as store
from app.sources import matches_region, parent_regions, source_region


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


def _date(meta: dict) -> str:
    if meta.get("published_at"):
        return "published " + time.strftime("%Y-%m-%d", time.gmtime(meta["published_at"]))
    if meta.get("verified_on"):
        return "last checked " + meta["verified_on"]
    if meta.get("fetched_at") and meta.get("source_type") != "library":
        return "last checked " + time.strftime("%Y-%m-%d", time.gmtime(meta["fetched_at"]))
    return "publication date unknown"


def _stale(meta: dict) -> bool:
    ttl_days = meta.get("ttl_days", 30)
    if meta.get("source_type") == "library":
        try:
            checked_on = date.fromisoformat(meta.get("verified_on", ""))
        except ValueError:
            return True
        today = date.fromisoformat(time.strftime("%Y-%m-%d", time.gmtime()))
        return (today - checked_on).days >= ttl_days
    return time.time() - (meta.get("fetched_at") or 0) >= ttl_days * 86400


def retrieve(query: str, country: str | None = None, topic: str | None = None,
             planner_needs_fresh: bool = False, top_k: int = 6, rerank: bool = True,
             alt_query: str | None = None, *, regional_only: bool = False) -> tuple[list[dict], bool]:
    if not query.strip():
        return [], True
    where_filter = None
    if country and country.lower() != "global":
        where_filter = {"country": {"$in": [country, country.upper(), "global", *parent_regions(country.upper())]}}
    raw_chunks = []
    retrieval_failed = False
    try:
        vec = llm.embed([query])
        if not vec:
            return [], True
        raw_chunks = store.query_chunks(vec[0], n_results=20, where=where_filter)
        if alt_query and alt_query.strip() and alt_query.strip() != query.strip():
            alt_vec = llm.embed([alt_query.strip()])
            if alt_vec:
                raw_chunks += store.query_chunks(alt_vec[0], n_results=20, where=where_filter)
        if where_filter and len({c.get("id") or i for i, c in enumerate(raw_chunks)}) < 3:
            raw_chunks += store.query_chunks(vec[0], n_results=20, where=None)
    except (OpenAIError, ChromaError, sqlite3.Error, AttributeError, OSError, RuntimeError, ValueError) as exc:
        logging.getLogger(__name__).warning("Local retrieval unavailable (%s)", type(exc).__name__)
        retrieval_failed = True
    strongest = {}
    for i, chunk in enumerate(raw_chunks):
        key = chunk.get("id") or i
        previous = strongest.get(key)
        if previous is None or chunk.get("similarity", 0.0) > previous.get("similarity", 0.0):
            strongest[key] = chunk
    raw_chunks = list(strongest.values())
    if regional_only:
        raw_chunks = filter_regional_chunks(raw_chunks, country)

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

    q_lower = query.lower()
    needs_live = (
        retrieval_failed or planner_needs_fresh or topic in DYNAMIC_TOPICS
        or any(kw in q_lower for kw in DYNAMIC_KEYWORDS)
        or any(_stale(c["metadata"]) for c in selected)
        or len(url_counts) < 2
        or selected[0].get("similarity", 0.0) < 0.40)
    return selected, needs_live


def merge_query_chunks(batches):
    """Keep each query represented and remove repeated chunks."""
    merged = {}
    for row in zip_longest(*batches):
        for chunk in row:
            if chunk:
                key = (chunk["metadata"].get("source_url"), chunk["text"])
                merged.setdefault(key, chunk)
    return list(merged.values())


def filter_regional_chunks(chunks, country):
    return [c for c in chunks if matches_region(country,
        c["metadata"].get("source_url", ""), c["metadata"].get("title", ""),
        c["metadata"].get("country"))]


def has_two_strong_sources(chunks):
    return len({chunk["metadata"].get("source_url") for chunk in chunks
                if chunk.get("similarity", 0) >= 0.40}) >= 2


def build_numbered_context(chunks: list[dict], live_results: list[dict] | None = None,
                           max_sources: int = 6, *, prefer_live: bool = False) -> tuple[str, list[dict]]:
    lib, rest = [], []
    for chunk in chunks:
        meta = chunk["metadata"]
        group = lib if not prefer_live and not _stale(meta) and (meta.get("source_type") == "library" or meta.get("publisher")) else rest
        group.append(chunk)
    lines, sources, seen_urls = [], [], set()

    def add(title, url, snippet, date_str, label, body, country=None, *, published=False):
        key = url.rstrip("/")
        if not url or key in seen_urls:
            return False
        seen_urls.add(key)
        idx = len(sources) + 1
        region = source_region(url, title, country)
        sources.append({"id": f"s{idx}", "title": title, "url": url, "snippet": snippet, "passage": body,
                        "date": date_str or "publication date unknown", "label": label, "region": region})
        date_label = f"published {date_str}" if published and date_str else date_str or "publication date unknown"
        lines.append(f"[{idx}] {title} ({label}, region {region or 'unknown'}, {date_label}, {url}):\n{body}\n")
        return len(sources) >= max_sources

    def add_indexed(group):
        grouped = {}
        for chunk in group:
            meta = chunk["metadata"]
            url = meta.get("source_url", "")
            label = SOURCE_LABELS.get(meta.get("source_type", "official"), "OTHER")
            date_str = _date(meta) + (" · refresh overdue" if _stale(meta) else "")
            version = meta.get("content_hash") if label != "VERIFIED" else None
            key = (url.rstrip("/"), label, date_str, meta.get("country"), version)
            grouped.setdefault(key, []).append(chunk)

        for (_, label, date_str, country, _), matches in grouped.items():
            meta = matches[0]["metadata"]
            passages = dict.fromkeys(chunk.get("text", "") for chunk in matches)
            body = "\n\n".join(list(passages)[:2])
            title = meta.get("title", "Verified Fact" if label == "VERIFIED" else "Official Source")
            if meta.get("current_url"):
                body += f"\nOfficial page for current information: {meta['current_url']}"
            if add(title[:200], meta.get("source_url", ""), body[:250], date_str, label, body, country):
                return True
        return False

    if add_indexed(lib):
        return "\n".join(lines), sources

    for item in (live_results or []):
        if not (item.get("snippet") or "").strip():
            continue
        if add(item.get("title", "Web Source")[:200], item.get("url", ""), item.get("snippet", "")[:400],
               item.get("date"), item.get("label", "OTHER"), item.get("snippet", "")[:400],
               item.get("region"), published=True):
            return "\n".join(lines), sources

    add_indexed(rest)
    return "\n".join(lines), sources
