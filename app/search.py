import os
import httpx
from app.sources import is_blocked, label_source, rank_sources

SERPER_URL = "https://google.serper.dev/search"
SEARCH_API_KEY = os.getenv("SEARCH_API_KEY", "")


def web_search(query: str, num_results: int = 5, prefer_recent: bool = False) -> list[dict]:
    api_key = os.getenv("SEARCH_API_KEY", SEARCH_API_KEY)
    if not api_key or not query.strip():
        return []

    headers = {"X-API-KEY": api_key, "Content-Type": "application/json"}
    payload = {"q": query, "num": num_results}

    try:
        resp = httpx.post(SERPER_URL, headers=headers, json=payload, timeout=8.0)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return []

    results = []
    for item in data.get("organic", []):
        link = item.get("link", "")
        if not link or is_blocked(link):
            continue

        date_val = item.get("date")
        results.append({
            "title": item.get("title", ""),
            "url": link,
            "snippet": item.get("snippet", ""),
            "date": date_val,
            "position": item.get("position", 99),
            "label": label_source(link),
        })

    return rank_sources(results, prefer_recent=prefer_recent)
