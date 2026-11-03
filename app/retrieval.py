import time
import app.llm as llm
import app.store as store

SOURCE_PRIORITIES = {
    "library": 1.0,
    "official": 0.9,
    "api": 0.8,
    "other": 0.5,
}

DYNAMIC_TOPICS = {"job_outlook", "scholarship", "finance", "admission"}
DYNAMIC_KEYWORDS = ["fees", "fee", "cutoff", "cutoffs", "deadline", "deadlines", "salary", "hiring", "layoff"]


def normalize_recency(fetched_at: int) -> float:
    if not fetched_at:
        return 0.5
    age_days = max(0, (time.time() - fetched_at) / 86400.0)
    if age_days <= 30:
        return 1.0
    if age_days <= 180:
        return max(0.5, 1.0 - (age_days - 30) / 300.0)
    return 0.5


def rank_chunk(chunk: dict) -> float:
    sim = chunk.get("similarity", 0.0)
    meta = chunk.get("metadata", {})
    stype = meta.get("source_type", "official")
    sprio = SOURCE_PRIORITIES.get(stype, 0.7)
    rec = normalize_recency(meta.get("fetched_at", 0))
    return 0.70 * sim + 0.15 * rec + 0.15 * sprio


SOURCE_LABELS = {"official": "OFFICIAL", "api": "API", "library": "VERIFIED"}


def retrieve(
    query: str,
    country: str | None = None,
    topic: str | None = None,
    planner_needs_fresh: bool = False,
    top_k: int = 6,
    rerank: bool = True,
) -> tuple[list[dict], bool]:
    if not query.strip():
        return [], True

    vec = llm.embed([query])
    if not vec:
        return [], True
    query_vec = vec[0]

    where_filter = None
    if country and country.lower() != "global":
        where_filter = {"country": {"$in": [country, country.upper(), "global"]}}

    raw_chunks = store.query_chunks(query_vec, n_results=20, where=where_filter)

    # Retry unfiltered if filtered query gave fewer than 3 results
    if where_filter and len(raw_chunks) < 3:
        raw_chunks = store.query_chunks(query_vec, n_results=20, where=None)

    # Filter by minimum similarity and rank
    scored = []
    for c in raw_chunks:
        if c.get("similarity", 0.0) >= 0.20:
            c["score"] = rank_chunk(c) if rerank else c["similarity"]
            scored.append(c)

    scored.sort(key=lambda x: x["score"], reverse=True)

    # Limit to max 2 chunks per source_url
    url_counts: dict[str, int] = {}
    selected: list[dict] = []
    for c in scored:
        url = c.get("metadata", {}).get("source_url", "")
        count = url_counts.get(url, 0)
        if count < 2:
            url_counts[url] = count + 1
            selected.append(c)
        if len(selected) >= top_k:
            break

    # Freshness gate
    q_lower = query.lower()
    has_dynamic_keyword = any(kw in q_lower for kw in DYNAMIC_KEYWORDS)
    is_dynamic_topic = topic in DYNAMIC_TOPICS if topic else False

    needs_live = False
    if planner_needs_fresh or is_dynamic_topic or has_dynamic_keyword:
        needs_live = True
    elif len(selected) < 2:
        needs_live = True
    elif selected and selected[0].get("similarity", 0.0) < 0.40:
        needs_live = True

    return selected, needs_live


def build_numbered_context(chunks: list[dict], live_results: list[dict] | None = None, max_sources: int = 6) -> tuple[str, list[dict]]:
    lines, sources = [], []
    seen_urls = set()

    for item in (live_results or []):
        url = item.get("url", "")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        idx = len(sources) + 1
        label = item.get("label", "OTHER")
        date_str = item.get("date") or "Recent"
        title = item.get("title", "Web Source")[:200]
        snippet = item.get("snippet", "")[:400]

        sources.append({
            "id": f"s{idx}",
            "title": title,
            "url": url,
            "snippet": snippet,
            "date": date_str,
            "label": label,
        })
        lines.append(f"[{idx}] {title} ({label}, published {date_str}, {url}):\n{snippet}\n")
        if len(sources) >= max_sources:
            return "\n".join(lines), sources

    for c in chunks:
        meta = c.get("metadata", {})
        url = meta.get("source_url", "")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        idx = len(sources) + 1
        title = meta.get("title", "Official Source")[:200]
        stype = SOURCE_LABELS.get(meta.get("source_type", "official"), "OTHER")
        date_str = "Recent"
        fetched_at = meta.get("fetched_at")
        if fetched_at:
            date_str = time.strftime("%Y-%m-%d", time.gmtime(fetched_at))

        sources.append({
            "id": f"s{idx}",
            "title": title,
            "url": url,
            "snippet": c.get("text", "")[:250],
            "date": date_str,
            "label": stype,
        })
        lines.append(f"[{idx}] {title} ({stype}, checked {date_str}, {url}):\n{c.get('text', '')}\n")
        if len(sources) >= max_sources:
            break

    return "\n".join(lines), sources
